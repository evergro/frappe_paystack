"""The third reminder amends an unpaid invoice with the late fee as a line (spec 010)."""

import re
from unittest.mock import patch

import frappe
from frappe.utils import flt, today

from frappe_paystack.api import make_payment_link
from frappe_paystack.tests.factories import (
    TEST_COMPANY,
    TEST_CUSTOMER,
    TEST_ITEM,
    PaymentLogFactory,
    SalesInvoiceFactory,
    cleanup_doc,
)
from frappe_paystack.tests.test_payment_reminders import (
    INVOICE_AMOUNT,
    ReminderTestCase,
)
from frappe_paystack.utils import late_fee_amendment as amendment
from frappe_paystack.utils import payment_reminders as reminders

PAYSTACK_ASKED = "frappe_paystack.utils.late_fee_amendment.last_transaction"


class AmendmentTestCase(ReminderTestCase):
    is_amendment_off = False

    def setUp(self) -> None:
        super().setUp()
        asked = patch(PAYSTACK_ASKED, return_value=None)
        self.paystack = asked.start()
        self.addCleanup(asked.stop)
        retirable = patch("frappe_paystack.utils.attempts.last_transaction", return_value=None)
        retirable.start()
        self.addCleanup(retirable.stop)

    def make_overdue(self, days: int) -> None:
        """Also backdate the posting date: ERPNext refuses a due date before it."""
        super().make_overdue(days)
        frappe.db.set_value(
            "Sales Invoice", self.invoice, "posting_date", frappe.utils.add_days(today(), -days - 7)
        )

    def raise_third(self) -> str | None:
        """Bring the invoice to its third reminder and return what that raised."""
        for days in (3, 7, 14):
            self.make_overdue(days)
            raised = self.remind()
            self.age_reminders()
        return raised

    def remind(self) -> str | None:
        raised = super().remind()
        if raised and frappe.db.exists("Sales Invoice", raised):
            self.addCleanup(self.delete_invoice, raised)
        return raised

    def delete_invoice(self, name: str) -> None:
        frappe.db.delete("Paystack Payment Log", {"linked_docname": name})
        frappe.db.delete("Payment Request", {"reference_name": name})
        cleanup_doc("Sales Invoice", name)

    def mark_part_paid(self) -> None:
        frappe.db.set_value("Sales Invoice", self.invoice, "outstanding_amount", INVOICE_AMOUNT - 100)


class TestAmendedInvoice(AmendmentTestCase):
    def test_an_unpaid_invoice_is_amended_with_the_fee_as_a_line(self):
        amended = frappe.get_doc("Sales Invoice", self.raise_third())

        self.assertEqual(amended.name, f"{self.invoice}-1")
        self.assertEqual(amended.amended_from, self.invoice)
        self.assertEqual(amended.docstatus, 1)
        self.assertEqual(frappe.db.get_value("Sales Invoice", self.invoice, "docstatus"), 2)
        fee_row = amended.items[-1]
        self.assertEqual((fee_row.item_code, fee_row.qty, flt(fee_row.rate)), ("Late Fee", 1, 100))
        self.assertEqual(flt(amended.grand_total), INVOICE_AMOUNT * 1.1)
        self.assertEqual(flt(amended.outstanding_amount), INVOICE_AMOUNT * 1.1)

    def test_the_fee_percent_and_the_day_come_from_the_settings(self):
        self.set_setting("late_fee_percent", 25)
        self.set_setting("third_reminder_days", 21)
        for days in (3, 7):
            self.make_overdue(days)
            self.remind()
            self.age_reminders()
        self.make_overdue(14)
        self.assertIsNone(self.remind())

        self.make_overdue(21)
        amended = frappe.get_doc("Sales Invoice", self.remind())

        self.assertEqual(flt(amended.items[-1].rate), INVOICE_AMOUNT * 0.25)
        self.assertEqual(flt(amended.grand_total), INVOICE_AMOUNT * 1.25)

    def test_it_keeps_the_customer_the_dates_and_the_payment_terms(self):
        amended = frappe.get_doc("Sales Invoice", self.raise_third())
        old = frappe.get_doc("Sales Invoice", self.invoice)

        self.assertEqual(amended.customer, old.customer)
        self.assertEqual(str(amended.posting_date), str(old.posting_date))
        self.assertEqual(str(amended.due_date), str(old.due_date))
        self.assertEqual(
            [str(row.due_date) for row in amended.payment_schedule],
            [str(row.due_date) for row in old.payment_schedule],
        )
        self.assertEqual(flt(amended.payment_schedule[0].payment_amount), flt(amended.grand_total))

    def test_it_keeps_the_subscription_link(self):
        subscription = frappe.db.get_value("Subscription", {"party": ["!=", ""]}, "name")
        frappe.db.set_value("Sales Invoice", self.invoice, "subscription", subscription)

        amended = frappe.get_doc("Sales Invoice", self.raise_third())

        self.assertEqual(amended.subscription, subscription)

    def test_a_second_run_changes_nothing(self):
        amended = self.raise_third()
        self.age_reminders()

        self.assertIsNone(reminders.remind_invoice(amended, self.settings()))
        due = reminders.get_due_invoices(TEST_COMPANY, self.settings())
        self.assertIn(amended, due)
        self.assertNotIn(self.invoice, due)
        self.assertEqual(
            frappe.get_all("Sales Invoice", {"amended_from": self.invoice}, pluck="name"), [amended]
        )

    def test_both_invoices_say_what_happened(self):
        amended = self.raise_third()

        for name in (self.invoice, amended):
            comment = frappe.db.get_value(
                "Comment",
                {"reference_doctype": "Sales Invoice", "reference_name": name, "comment_type": "Comment"},
                "content",
            )
            self.assertIn("100.00", comment)
        self.assertIn(
            amended,
            frappe.db.get_value(
                "Comment", {"reference_name": self.invoice, "comment_type": "Comment"}, "content"
            ),
        )

    def test_the_fee_is_not_discounted_by_a_percentage_discount(self):
        discounted = self.make_discounted_invoice()
        doc = frappe.get_doc("Sales Invoice", discounted)

        amended = amendment.amend_with_late_fee(doc, 10)
        self.addCleanup(self.delete_invoice, amended.name)

        # 1000 less 10% is 900, so the fee is 90 and is not itself discounted
        self.assertEqual(flt(amended.items[-1].amount), 90)
        self.assertEqual(flt(amended.grand_total), 990)

    def make_discounted_invoice(self) -> str:
        discounted = frappe.get_doc(
            {
                "doctype": "Sales Invoice",
                "customer": TEST_CUSTOMER,
                "company": TEST_COMPANY,
                "posting_date": frappe.utils.add_days(today(), -21),
                "due_date": frappe.utils.add_days(today(), -14),
                "set_posting_time": 1,
                "currency": frappe.db.get_value("Company", TEST_COMPANY, "default_currency"),
                "additional_discount_percentage": 10,
                "items": [
                    {
                        "item_code": TEST_ITEM,
                        "qty": 1,
                        "rate": INVOICE_AMOUNT,
                        "price_list_rate": INVOICE_AMOUNT,
                    }
                ],
            }
        )
        discounted.flags.ignore_permissions = True
        discounted.insert()
        discounted.submit()
        self.addCleanup(SalesInvoiceFactory.cleanup, discounted.name)
        return discounted.name


class TestWhatIsLeftAlone(AmendmentTestCase):
    def assert_falls_back_to_dunning(self, fee: float = 100) -> None:
        raised = self.raise_third()

        self.assertTrue(frappe.db.exists("Dunning", raised))
        self.assertEqual(frappe.db.get_value("Dunning", raised, "dunning_fee"), fee)
        self.assertEqual(frappe.db.get_value("Sales Invoice", self.invoice, "docstatus"), 1)
        self.assertFalse(frappe.db.exists("Sales Invoice", {"amended_from": self.invoice}))

    def test_a_part_paid_invoice_keeps_the_dunning_fee(self):
        self.mark_part_paid()
        self.assert_falls_back_to_dunning(fee=90)

    def test_an_invoice_with_an_advance_is_left_alone(self):
        frappe.db.set_value("Sales Invoice", self.invoice, "total_advance", 50)
        self.assert_falls_back_to_dunning()

    def test_an_invoice_with_a_credit_note_is_left_alone(self):
        with patch.object(
            amendment.frappe.db,
            "exists",
            side_effect=lambda doctype, *args: (
                doctype == "Sales Invoice"
                and bool(args and isinstance(args[0], dict) and args[0].get("return_against"))
            ),
        ):
            self.assertTrue(amendment.has_payment_record(frappe.get_doc("Sales Invoice", self.invoice)))

    def test_an_invoice_with_a_payment_entry_row_is_left_alone(self):
        row = frappe.get_doc(
            {
                "doctype": "Payment Entry Reference",
                "reference_doctype": "Sales Invoice",
                "reference_name": self.invoice,
                "parenttype": "Payment Entry",
                "parent": "PE-TEST",
                "parentfield": "references",
                "docstatus": 0,
            }
        )
        row.db_insert()
        self.addCleanup(frappe.db.delete, "Payment Entry Reference", {"parent": "PE-TEST"})

        self.assertTrue(amendment.has_payment_record(frappe.get_doc("Sales Invoice", self.invoice)))

    def test_amending_directly_refuses_an_invoice_with_money_on_it(self):
        self.mark_part_paid()

        with self.assertRaises(frappe.ValidationError):
            amendment.amend_with_late_fee(frappe.get_doc("Sales Invoice", self.invoice), 10)
        self.assertEqual(frappe.db.get_value("Sales Invoice", self.invoice, "docstatus"), 1)

    def test_a_log_that_holds_money_leaves_it_alone(self):
        log = PaymentLogFactory.create(linked_docname=self.invoice, amount=INVOICE_AMOUNT)
        self.addCleanup(frappe.db.delete, "Paystack Payment Log", {"name": log})
        frappe.db.set_value("Paystack Payment Log", log, "amount_paid", 100)

        self.assertFalse(amendment.is_amendable(frappe.get_doc("Sales Invoice", self.invoice)))

    def test_money_paystack_holds_for_a_pending_log_leaves_it_alone(self):
        log = PaymentLogFactory.create(linked_docname=self.invoice, amount=INVOICE_AMOUNT)
        self.addCleanup(frappe.db.delete, "Paystack Payment Log", {"name": log})
        self.paystack.return_value = {"status": "success"}

        self.assertFalse(amendment.is_amendable(frappe.get_doc("Sales Invoice", self.invoice)))

    def test_a_request_that_is_not_open_leaves_it_alone(self):
        with patch.object(amendment.frappe, "get_all", return_value=["Paid"]):
            self.assertTrue(amendment.has_paid_request(frappe.get_doc("Sales Invoice", self.invoice)))

    def test_an_invoice_that_already_has_the_fee_is_not_amended_again(self):
        amended = frappe.get_doc("Sales Invoice", self.raise_third())

        self.assertFalse(amendment.is_amendable(amended))


class TestOneFailureDoesNotStopTheOthers(AmendmentTestCase):
    def test_the_next_invoice_is_still_amended(self):
        second = SalesInvoiceFactory.create(rate=500)
        self.addCleanup(SalesInvoiceFactory.cleanup, second)
        frappe.db.set_value(
            "Sales Invoice",
            second,
            {
                "posting_date": frappe.utils.add_days(today(), -21),
                "due_date": frappe.utils.add_days(today(), -14),
            },
        )
        frappe.db.set_value(
            "Payment Schedule", {"parent": second}, "due_date", frappe.utils.add_days(today(), -14)
        )
        self.make_overdue(14)
        real = amendment.amend_with_late_fee

        def fail_for_the_first(doc, percent):
            if doc.name == self.invoice:
                frappe.throw("boom")
            return real(doc, percent)

        with (
            patch.object(reminders, "amend_with_late_fee", side_effect=fail_for_the_first),
            patch.object(reminders, "get_next_level", return_value=reminders.FEE_LEVEL),
        ):
            for name in (self.invoice, second):
                reminders.remind_with_savepoint(name, self.settings())

        self.assertEqual(frappe.db.get_value("Sales Invoice", self.invoice, "docstatus"), 1)
        amended = frappe.get_all("Sales Invoice", {"amended_from": second}, pluck="name")
        self.assertEqual(len(amended), 1)
        self.addCleanup(self.delete_invoice, amended[0])
        self.assertTrue(frappe.db.exists("Error Log", {"reference_name": self.invoice}))
        self.addCleanup(frappe.db.delete, "Error Log", {"reference_name": self.invoice})


class TestLinksAndEmail(AmendmentTestCase):
    def test_the_old_pay_link_and_request_are_closed_and_the_new_link_bills_the_new_total(self):
        old_url = make_payment_link(frappe.get_doc("Sales Invoice", self.invoice))
        old_log = old_url.rsplit("/", 1)[1]
        self.addCleanup(frappe.db.delete, "Paystack Payment Log", {"name": old_log})
        request = frappe.db.get_value("Paystack Payment Log", old_log, "payment_request")
        self.assertEqual(frappe.db.get_value("Payment Request", request, "docstatus"), 1)
        # A link opened in the last hour holds the reminders back
        frappe.db.set_value(
            "Paystack Payment Log",
            old_log,
            "modified",
            frappe.utils.add_to_date(None, hours=-3),
            update_modified=False,
        )

        amended = self.raise_third()

        self.assertFalse(frappe.db.exists("Paystack Payment Log", old_log))
        self.assertEqual(frappe.db.get_value("Payment Request", request, "docstatus"), 2)
        link = re.search(r"/paystack-checkout/([^\"]+)", self.mail.call_args.kwargs["message"]).group(1)
        self.addCleanup(frappe.db.delete, "Paystack Payment Log", {"name": link})
        self.assertEqual(frappe.db.get_value("Paystack Payment Log", link, "linked_docname"), amended)
        self.assertEqual(frappe.db.get_value("Paystack Payment Log", link, "amount"), INVOICE_AMOUNT * 1.1)
        self.assertEqual(
            frappe.db.get_value(
                "Payment Request", {"reference_name": amended, "docstatus": 1}, "grand_total"
            ),
            INVOICE_AMOUNT * 1.1,
        )

    def test_nothing_is_emailed_but_the_reminder(self):
        amended = self.raise_third()

        self.assertEqual(self.mail.call_count, 3)
        self.assertNotIn(amended, [call.kwargs.get("name") for call in self.enqueue.call_args_list])
        self.assertEqual(self.mail.call_args.kwargs["reference_name"], amended)

    def test_the_email_is_about_the_amended_invoice(self):
        amended = self.raise_third()
        kwargs = self.mail.call_args.kwargs
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", kwargs["message"]))

        self.assertIn(amended, kwargs["subject"])
        self.assertIn(f"{amended}, which replaces {self.invoice}", text.replace(" ,", ","))
        self.assertIn("Late fee (10%): R100,00", text)
        self.assertIn("Total to pay: R1 100,00", text)
        self.assertFalse(self.attach_print.called)

    def test_a_customer_who_switched_reminders_off_gets_the_amendment_but_no_email(self):
        with patch.object(reminders, "is_email_allowed", return_value=False):
            for days in (3, 7):
                self.make_overdue(days)
                self.remind()
                self.age_reminders()
            self.mail.reset_mock()
            self.make_overdue(14)
            amended = self.remind()

        self.assertEqual(amended, f"{self.invoice}-1")
        self.mail.assert_not_called()


class TestOverdueJobFailures(AmendmentTestCase):
    """Production, 2026-12-18: one refused amendment stopped the whole job."""

    def bring_to_third(self) -> None:
        for days in (3, 7):
            self.make_overdue(days)
            self.remind()
            self.age_reminders()
        self.make_overdue(14)

    def use_due_on_receipt_terms(self) -> None:
        template = "_Test Due on Receipt"
        if not frappe.db.exists("Payment Terms Template", template):
            frappe.get_doc(
                {
                    "doctype": "Payment Terms Template",
                    "template_name": template,
                    "terms": [{"invoice_portion": 100, "due_date_based_on": "Day(s) after invoice date"}],
                }
            ).insert(ignore_permissions=True)
        for doctype, name, field, value in (
            ("Customer", TEST_CUSTOMER, "payment_terms", template),
            ("Accounts Settings", None, "credit_controller", None),
        ):
            previous = frappe.db.get_value(doctype, name or doctype, field) if name else None
            if not name:
                previous = frappe.db.get_single_value(doctype, field)
            self.addCleanup(frappe.db.set_value, doctype, name or doctype, field, previous)
            frappe.db.set_value(doctype, name or doctype, field, value)

    def test_a_due_date_past_the_customers_terms_is_still_amended(self):
        self.bring_to_third()
        self.use_due_on_receipt_terms()

        amended = self.remind()

        self.assertEqual(frappe.db.get_value("Sales Invoice", amended, "amended_from"), self.invoice)
        self.assertEqual(frappe.db.get_value("Sales Invoice", amended, "docstatus"), 1)

    def test_a_refused_replacement_leaves_the_invoice_as_it_was(self):
        self.bring_to_third()
        # A link on the invoice makes the job ask Paystack, which files an Integration Request and commits
        log = PaymentLogFactory.create(linked_doctype="Sales Invoice", linked_docname=self.invoice)
        # A link touched in the last hour would hold the reminder back
        frappe.db.set_value("Paystack Payment Log", log, "modified", "2000-01-01", update_modified=False)

        def ask_paystack(*args):
            frappe.db.commit()

        self.paystack.side_effect = ask_paystack
        self.paid_on_paystack.side_effect = ask_paystack
        with patch.object(amendment, "check_total", side_effect=frappe.ValidationError("refused")):
            reminders.remind_with_savepoint(self.invoice, self.settings())

        self.assertTrue(self.paystack.called)
        self.assertEqual(frappe.db.get_value("Sales Invoice", self.invoice, "docstatus"), 1)
        self.assertFalse(frappe.db.exists("Sales Invoice", {"amended_from": self.invoice}))

    def test_a_lost_savepoint_does_not_stop_the_run(self):
        def lose_the_savepoint(invoice, settings):
            if invoice == "first":
                frappe.db.sql("release savepoint payment_reminder")
                raise frappe.ValidationError("refused")

        with (
            patch.object(reminders, "get_reminder_companies", return_value=[TEST_COMPANY]),
            patch.object(reminders, "get_due_invoices", return_value=["first", "second"]),
            patch.object(reminders, "remind_invoice", side_effect=lose_the_savepoint) as remind,
            patch.object(reminders, "log_error_for") as log_error,
            patch("frappe_paystack.utils.service_pause.update_service_pauses") as pauses,
            patch.object(frappe.db, "commit"),
        ):
            reminders.send_payment_reminders()

        self.assertEqual(remind.call_count, 2)
        log_error.assert_called_once()
        pauses.assert_called_once()
