"""Payment reminders: a Dunning at 3, 7 and 14 days, a late fee on the third (spec 008)."""

from unittest.mock import patch

import frappe
from frappe.utils import add_days, flt, today

from frappe_paystack.api import get_payable_amount, log_pending_payment
from frappe_paystack.tests.factories import TEST_COMPANY, PaymentLogFactory, cleanup_doc
from frappe_paystack.tests.test_invoice_emails import InvoiceEmailTestCase
from frappe_paystack.utils import payment_reminders as reminders

INVOICE_AMOUNT = 1000.0
MAIL = "frappe_paystack.utils.payment_reminders.frappe.sendmail"
ATTACH_PRINT = "frappe_paystack.utils.payment_reminders.frappe.attach_print"


class ReminderTestCase(InvoiceEmailTestCase):
    """An unpaid invoice of a company that sends reminders."""

    def setUp(self) -> None:
        super().setUp()
        self.set_setting("send_payment_reminders", 1)
        # No card: a reminder is due unless a test gives the customer one.
        patcher = patch.object(reminders, "auto_charge_companies", return_value=[])
        self.auto_charge = patcher.start()
        self.addCleanup(patcher.stop)
        frappe.db.delete("Paystack Payment Log", {"linked_docname": self.invoice})
        self.make_overdue(0)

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
