"""Payment reminders: a Dunning at 3, 7 and 14 days, a late fee on the third (spec 008)."""

import re
from unittest.mock import patch

import frappe
from frappe.utils import add_days, flt, today
from portal.services.notifications import save_settings

from frappe_paystack.api import get_payable_amount, log_pending_payment
from frappe_paystack.tests.factories import (
    TEST_COMPANY,
    TEST_CUSTOMER,
    PaymentLogFactory,
    cleanup_doc,
)
from frappe_paystack.tests.test_invoice_emails import InvoiceEmailTestCase
from frappe_paystack.utils import payment_reminders as reminders

INVOICE_AMOUNT = 1000.0
MAIL = "frappe.sendmail"
ATTACH_PRINT = "frappe_paystack.utils.payment_reminders.frappe.attach_print"
PDF = {"fname": "invoice.pdf", "fcontent": b"%PDF"}


class ReminderTestCase(InvoiceEmailTestCase):
    """An unpaid invoice of a company that sends reminders."""

    # The third reminder amends an unpaid invoice (spec 010); these tests are about the Dunning that carries the fee
    # for an invoice that cannot be amended.
    is_amendment_off = True

    def setUp(self) -> None:
        super().setUp()
        if self.is_amendment_off:
            amendment = patch.object(reminders, "is_amendable", return_value=False)
            amendment.start()
            self.addCleanup(amendment.stop)
        self.set_setting("send_payment_reminders", 1)
        # No card: a reminder is due unless a test gives the customer one.
        patcher = patch.object(reminders, "auto_charge_companies", return_value=[])
        self.auto_charge = patcher.start()
        self.addCleanup(patcher.stop)
        frappe.db.delete("Paystack Payment Log", {"linked_docname": self.invoice})
        self.make_overdue(0)
        # The test site has no gateway secret, which a checkout link needs.
        keys = patch(
            "frappe_paystack.api.resolve_paystack_settings",
            return_value={"secret_key": "test"},
        )
        keys.start()
        self.addCleanup(keys.stop)
        # Paystack is not asked whether an old link was paid.
        paid = patch(
            "frappe_paystack.utils.stale_links.has_payment_on_last_attempt",
            return_value=False,
        )
        self.paid_on_paystack = paid.start()
        self.addCleanup(paid.stop)
        for target in (MAIL, ATTACH_PRINT):
            patcher = patch(
                target, return_value=PDF if target == ATTACH_PRINT else None
            )
            mock = patcher.start()
            self.addCleanup(patcher.stop)
            setattr(self, "attach_print" if target == ATTACH_PRINT else "mail", mock)

    def make_overdue(self, days: int) -> None:
        due = add_days(today(), -days)
        frappe.db.set_value("Sales Invoice", self.invoice, "due_date", due)
        frappe.db.set_value(
            "Payment Schedule", {"parent": self.invoice}, "due_date", due
        )

    def set_setting(self, field: str, value) -> None:
        """Change a gateway setting for one test; the test gateway outlives the rollback."""
        previous = frappe.db.get_value("Paystack Gateway Setting", self.gateway, field)
        self.addCleanup(
            frappe.db.set_value,
            "Paystack Gateway Setting",
            self.gateway,
            field,
            previous,
        )
        frappe.db.set_value("Paystack Gateway Setting", self.gateway, field, value)

    def settings(self):
        return reminders.get_reminder_settings(TEST_COMPANY)

    def remind(self) -> str | None:
        """Run one reminder for the invoice and keep the Dunning for cleanup."""
        dunning = reminders.remind_invoice(self.invoice, self.settings())
        if dunning:
            self.addCleanup(cleanup_doc, "Dunning", dunning)
        return dunning

    def level_of(self, dunning: str) -> int:
        return frappe.db.get_value(
            "Overdue Payment", {"parent": dunning}, "dunning_level"
        )

    def age_reminders(self) -> None:
        """Make earlier Dunnings yesterday's, so the next level is not held back by the one-a-day rule."""
        frappe.db.set_value(
            "Dunning",
            {
                "customer": frappe.db.get_value(
                    "Sales Invoice", self.invoice, "customer"
                )
            },
            "posting_date",
            add_days(today(), -1),
        )


class TestReminderLevels(ReminderTestCase):
    def test_nothing_is_due_before_the_first_reminder_day(self):
        self.make_overdue(2)

        self.assertIsNone(self.remind())

    def test_the_first_reminder_goes_on_day_three(self):
        self.make_overdue(3)
        dunning = self.remind()

        self.assertEqual(self.level_of(dunning), 1)
        self.assertEqual(frappe.db.get_value("Dunning", dunning, "dunning_fee"), 0)

    def test_the_second_waits_for_day_seven(self):
        self.make_overdue(3)
        self.remind()
        self.age_reminders()
        self.make_overdue(6)
        self.assertIsNone(self.remind())

        self.make_overdue(7)
        self.assertEqual(self.level_of(self.remind()), 2)

    def test_the_third_waits_for_day_fourteen_and_stops_there(self):
        for days in (3, 7, 14):
            self.make_overdue(days)
            self.assertIsNotNone(self.remind())
            self.age_reminders()
        self.make_overdue(20)

        self.assertIsNone(self.remind())

    def test_never_two_reminders_on_one_day(self):
        self.make_overdue(14)
        self.assertEqual(self.level_of(self.remind()), 1)

        self.assertIsNone(self.remind())

    def test_the_days_are_settings(self):
        self.set_setting("first_reminder_days", 5)
        self.make_overdue(4)
        self.assertIsNone(self.remind())

        self.make_overdue(5)
        self.assertIsNotNone(self.remind())

    def test_the_switch_off_sends_nothing(self):
        self.set_setting("send_payment_reminders", 0)
        self.make_overdue(3)

        self.assertIsNone(self.settings())
        self.assertEqual(reminders.get_reminder_companies(), [])

    def test_an_invoice_older_than_the_look_back_window_is_left_to_staff(self):
        self.set_setting("collection_lookback_days", 60)
        self.make_overdue(61)
        self.assertNotIn(
            self.invoice, reminders.get_due_invoices(TEST_COMPANY, self.settings())
        )

        self.make_overdue(59)
        self.assertIn(
            self.invoice, reminders.get_due_invoices(TEST_COMPANY, self.settings())
        )

    def test_older_invoices_never_crowd_out_a_newly_overdue_one(self):
        older = frappe.copy_doc(frappe.get_doc("Sales Invoice", self.invoice))
        older.insert(ignore_permissions=True)
        older.reload()
        older.submit()
        self.addCleanup(cleanup_doc, "Sales Invoice", older.name)
        frappe.db.set_value("Sales Invoice", older.name, "due_date", add_days(today(), -30))
        self.make_overdue(3)

        # A limit of 1 stands for the run's old limit of 50
        with patch.object(reminders, "COLLECTION_LIMIT", 1, create=True):
            due = reminders.get_due_invoices(TEST_COMPANY, self.settings())

        self.assertIn(older.name, due)
        self.assertIn(self.invoice, due)

    def test_a_paid_invoice_is_not_due(self):
        self.make_overdue(3)
        frappe.db.set_value(
            "Sales Invoice", self.invoice, {"outstanding_amount": 0, "status": "Paid"}
        )

        self.assertNotIn(
            self.invoice, reminders.get_due_invoices(TEST_COMPANY, self.settings())
        )


class TestLateFee(ReminderTestCase):
    def raise_third(self):
        for days in (3, 7, 14):
            self.make_overdue(days)
            dunning = self.remind()
            self.age_reminders()
        return frappe.get_doc("Dunning", dunning)

    def test_the_third_reminder_adds_ten_percent_of_what_is_outstanding(self):
        dunning = self.raise_third()

        self.assertAlmostEqual(flt(dunning.dunning_fee), INVOICE_AMOUNT * 0.1, places=2)
        self.assertAlmostEqual(flt(dunning.grand_total), INVOICE_AMOUNT * 1.1, places=2)

    def test_the_first_two_have_no_fee(self):
        for days in (3, 7):
            self.make_overdue(days)
            dunning = frappe.get_doc("Dunning", self.remind())
            self.age_reminders()
            self.assertEqual(flt(dunning.grand_total), INVOICE_AMOUNT)

    def test_the_fee_percent_is_a_setting(self):
        self.set_setting("late_fee_percent", 25)

        self.assertAlmostEqual(
            flt(self.raise_third().dunning_fee), INVOICE_AMOUNT * 0.25, places=2
        )

    def test_the_fee_is_collected_by_the_pay_link(self):
        dunning = self.raise_third()
        log = log_pending_payment(
            dunning, get_payable_amount(dunning), dunning.currency
        )
        self.addCleanup(PaymentLogFactory.cleanup, log.name)

        self.assertAlmostEqual(flt(log.amount), INVOICE_AMOUNT * 1.1, places=2)
        self.assertAlmostEqual(
            get_payable_amount(dunning), INVOICE_AMOUNT * 1.1, places=2
        )

    def test_the_invoice_itself_is_not_changed(self):
        self.raise_third()

        self.assertEqual(
            frappe.db.get_value("Sales Invoice", self.invoice, "grand_total"),
            INVOICE_AMOUNT,
        )

    def test_a_company_without_an_income_account_stops_loudly(self):
        for days in (3, 7):
            self.make_overdue(days)
            self.remind()
            self.age_reminders()
        self.make_overdue(14)
        original = frappe.db.get_value(
            "Company", TEST_COMPANY, "default_income_account"
        )
        self.addCleanup(
            frappe.db.set_value,
            "Company",
            TEST_COMPANY,
            "default_income_account",
            original,
        )
        frappe.db.set_value("Company", TEST_COMPANY, "default_income_account", None)

        with self.assertRaises(frappe.ValidationError):
            self.remind()


class TestChargeFirst(ReminderTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.make_overdue(3)
        self.auto_charge.return_value = [TEST_COMPANY]

    def test_a_consented_card_is_charged_not_reminded(self):
        self.give_card(consent=True)

        self.assertIsNone(self.remind())

    def test_a_card_without_consent_gets_the_reminder(self):
        self.give_card(consent=False)

        self.assertIsNotNone(self.remind())

    def test_a_company_that_does_not_auto_charge_reminds(self):
        self.give_card(consent=True)
        self.auto_charge.return_value = []

        self.assertIsNotNone(self.remind())

    def test_a_commercial_customer_is_reminded(self):
        self.give_card(consent=True)
        self.make_commercial()

        self.assertIsNotNone(self.remind())

    def test_a_failed_charge_starts_the_reminders(self):
        card = self.give_card(consent=True)
        self.add_charge_log(card, "Failed")

        self.assertIsNotNone(self.remind())

    def test_a_charge_in_flight_holds_the_reminders_back(self):
        card = self.give_card(consent=True)
        self.add_charge_log(card, "Pending")

        self.assertIsNone(self.remind())

    def test_a_payment_being_booked_holds_the_reminders_back(self):
        self.auto_charge.return_value = []
        log = self.add_charge_log(None, "Processed")

        try:
            self.assertIsNone(self.remind())
        finally:
            # A Processed log cannot be deleted by the test cleanup.
            frappe.db.set_value("Paystack Payment Log", log, "status", "Pending")

    def add_charge_log(self, card: str | None, status: str) -> str:
        log = PaymentLogFactory.create(
            linked_docname=self.invoice, amount=INVOICE_AMOUNT
        )
        self.addCleanup(frappe.db.delete, "Paystack Payment Log", {"name": log})
        values = {"status": status}
        if card:
            values["customer_authorization"] = card
        frappe.db.set_value("Paystack Payment Log", log, values)
        return log


class TestReminderEmail(ReminderTestCase):
    def send_level(self, level: int) -> dict:
        """Run the reminders up to a level and return what the last one sent."""
        for days in (3, 7, 14)[:level]:
            self.make_overdue(days)
            self.assertIsNotNone(self.remind())
            self.age_reminders()
        return self.mail.call_args.kwargs

    def text_of(self, kwargs: dict) -> str:
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", kwargs["message"]))
        return re.sub(r" ([,.])", r"\1", text)

    def test_a_link_customer_gets_the_pay_link_and_no_pdf(self):
        kwargs = self.send_level(1)

        self.assertIn("/paystack-checkout/", kwargs["message"])
        self.assertIn("Pay now", kwargs["message"])
        # A reminder carries no PDF (spec 061 Decision 35)
        self.assertFalse(kwargs.get("attachments"))
        self.assertNotIn("attached to this email", kwargs["message"])
        self.assertEqual(kwargs["reference_doctype"], "Dunning")
        self.assertIn(self.invoice, kwargs["subject"])
        self.assertTrue(kwargs["subject"].startswith("Evergro Landscapers: "))

    def test_the_pay_link_bills_the_dunning_total(self):
        kwargs = self.send_level(3)
        reference = re.search(r"/paystack-checkout/([^\"]+)", kwargs["message"]).group(
            1
        )
        self.addCleanup(frappe.db.delete, "Paystack Payment Log", {"name": reference})

        self.assertEqual(
            frappe.db.get_value("Paystack Payment Log", reference, "linked_doctype"),
            "Dunning",
        )
        self.assertEqual(
            frappe.db.get_value("Paystack Payment Log", reference, "amount"), 1100
        )

    def test_each_level_has_its_own_subject_and_words(self):
        subjects = []
        for level in (1, 2, 3):
            kwargs = self.send_level(1) if level == 1 else self.next_level(level)
            subjects.append(kwargs["subject"])
        self.assertEqual(len(set(subjects)), 3)
        self.assertTrue(all(subject.startswith("Evergro Landscapers: ") for subject in subjects))
        self.assertIn("Late fee added", subjects[2])

    def next_level(self, level: int) -> dict:
        self.make_overdue((3, 7, 14)[level - 1])
        self.assertIsNotNone(self.remind())
        self.age_reminders()
        return self.mail.call_args.kwargs

    def test_the_third_reminder_shows_the_fee_and_the_total(self):
        text = self.text_of(self.send_level(3))

        self.assertIn("Late fee (10%): R100,00", text)
        self.assertIn("Total to pay: R1 100,00", text)

    def test_the_first_reminder_shows_no_fee(self):
        self.assertNotIn("Late fee (", self.text_of(self.send_level(1)))

    def test_a_commercial_customer_gets_eft_wording_and_no_link(self):
        self.make_commercial()
        kwargs = self.send_level(3)
        text = self.text_of(kwargs)

        self.assertNotIn("paystack-checkout", kwargs["message"])
        self.assertNotIn("Pay now", kwargs["message"])
        self.assertIn(f"use {self.invoice} as the payment reference", text)
        self.assertIn("Total to pay: R1 100,00", text)
        self.assertFalse(kwargs.get("attachments"))
        self.assertFalse(
            frappe.db.exists("Paystack Payment Log", {"linked_doctype": "Dunning"})
        )

    def test_the_terms_say_the_late_fee_and_the_pause(self):
        text = self.text_of(self.send_level(1))

        self.assertIn(
            "If an invoice is still unpaid 14 days after its due date, we add a 10% late fee. "
            "Visits go on hold when it is 14 days overdue.",
            text,
        )

    def test_a_customer_who_switched_reminders_off_gets_the_dunning_and_the_fee_but_no_email(
        self,
    ):
        save_settings(TEST_CUSTOMER, "email", {"invoices": False})
        self.addCleanup(
            frappe.db.delete,
            "Customer Notification Setting",
            {"customer": TEST_CUSTOMER},
        )
        for days in (3, 7, 14):
            self.make_overdue(days)
            dunning = self.remind()
            self.age_reminders()

        self.assertEqual(self.level_of(dunning), 3)
        self.assertEqual(frappe.db.get_value("Dunning", dunning, "dunning_fee"), 100)
        self.mail.assert_not_called()

    def test_without_an_email_address_there_is_no_dunning(self):
        frappe.db.set_value("Customer", TEST_CUSTOMER, "email_id", None)
        frappe.db.set_value("Sales Invoice", self.invoice, "contact_email", None)
        self.make_overdue(3)

        self.assertIsNone(self.remind())
        self.assertEqual(reminders.get_reminders_sent(self.invoice), [])

    def test_a_failed_send_is_logged_and_the_dunning_stands(self):
        """The Notification catches its own send errors, as every Notification does (spec 011)."""
        self.mail.side_effect = Exception("mail server down")
        self.make_overdue(3)

        dunning = self.remind()

        self.assertEqual(self.level_of(dunning), 1)
        self.assertTrue(
            frappe.db.exists("Error Log", {"reference_doctype": "Notification", "reference_name": "Payment Reminder 1"})
        )


class TestEarlierLinks(ReminderTestCase):
    def link_of(self, dunning: str) -> str:
        doc = frappe.get_doc("Dunning", dunning)
        log = log_pending_payment(doc, doc.grand_total, doc.currency)
        self.addCleanup(frappe.db.delete, "Paystack Payment Log", {"name": log.name})
        return log.name

    def first_two(self) -> list[str]:
        """Raise levels 1 and 2, then give each an unpaid link (level 2 would have closed level 1's)."""
        dunnings = []
        for days in (3, 7):
            self.make_overdue(days)
            dunnings.append(self.remind())
            self.age_reminders()
        return [self.link_of(dunning) for dunning in dunnings]

    def test_a_new_reminder_deletes_the_older_unpaid_links(self):
        first, second = self.first_two()
        self.make_overdue(14)
        self.remind()

        self.assertFalse(frappe.db.exists("Paystack Payment Log", first))
        self.assertFalse(frappe.db.exists("Paystack Payment Log", second))

    def test_a_link_with_a_payment_on_paystack_is_kept(self):
        first, _second = self.first_two()
        self.make_overdue(14)
        self.paid_on_paystack.return_value = True
        self.remind()

        self.assertTrue(frappe.db.exists("Paystack Payment Log", first))

    def test_a_log_holding_money_is_never_touched(self):
        first, _second = self.first_two()
        frappe.db.set_value("Paystack Payment Log", first, "amount_paid", 100)
        self.make_overdue(14)
        self.remind()

        self.assertTrue(frappe.db.exists("Paystack Payment Log", first))


class TestRunReport(ReminderTestCase):
    """The run names what failed, and the pauses and the other invoices never wait on it (spec 012)."""

    def run_reminders(self, remind_invoice, due=("first", "second")):
        with (
            patch.object(reminders, "get_reminder_companies", return_value=[TEST_COMPANY]),
            patch.object(reminders, "get_due_invoices", return_value=list(due)),
            patch.object(reminders, "remind_invoice", side_effect=remind_invoice),
            patch.object(reminders, "log_error_for") as log_error,
            patch("frappe_paystack.utils.service_pause.update_service_pauses") as pauses,
            patch.object(frappe.db, "commit"),
        ):
            failed = reminders.send_payment_reminders()
        return failed, log_error, pauses

    def refuse_first(self, invoice, settings):
        if invoice == "first":
            frappe.throw("refused")

    def test_the_run_returns_the_invoices_that_failed(self):
        failed, log_error, pauses = self.run_reminders(self.refuse_first)

        self.assertEqual(failed, ["first"])
        log_error.assert_called_once()
        pauses.assert_called_once()

    def test_a_clean_run_returns_nothing(self):
        failed, log_error, pauses = self.run_reminders(lambda invoice, settings: None)

        self.assertEqual(failed, [])
        log_error.assert_not_called()

    def test_the_pauses_run_when_a_company_cannot_be_read(self):
        with (
            patch.object(reminders, "get_reminder_companies", return_value=[TEST_COMPANY]),
            patch.object(reminders, "get_due_invoices", side_effect=frappe.ValidationError("lookup")),
            patch.object(reminders, "log_error_for") as log_error,
            patch("frappe_paystack.utils.service_pause.update_service_pauses") as pauses,
            patch.object(frappe.db, "commit"),
        ):
            failed = reminders.send_payment_reminders()

        self.assertEqual(failed, [TEST_COMPANY])
        log_error.assert_called_once()
        pauses.assert_called_once()

    def test_a_failing_pause_is_logged_and_reported(self):
        with (
            patch.object(reminders, "get_reminder_companies", return_value=[]),
            patch.object(reminders, "log_error_for") as log_error,
            patch(
                "frappe_paystack.utils.service_pause.update_service_pauses",
                side_effect=frappe.ValidationError("pause"),
            ),
            patch.object(frappe.db, "commit"),
        ):
            failed = reminders.send_payment_reminders()

        self.assertEqual(failed, ["service pauses"])
        log_error.assert_called_once()

    def test_the_daily_job_fails_loudly_after_it_finished_everything(self):
        from frappe_paystack.utils.subscription import collect_subscription_payments

        with (
            patch("frappe_paystack.utils.subscription.collection_queue", return_value=[]),
            patch("frappe_paystack.utils.overdue_collection.collect_overdue_payments"),
            patch.object(reminders, "send_payment_reminders", return_value=["IN1", "IN2"]),
            patch.object(frappe.db, "commit"),
        ):
            with self.assertRaises(frappe.ValidationError) as caught:
                collect_subscription_payments()

        self.assertIn("IN1", str(caught.exception))
        self.assertIn("IN2", str(caught.exception))
