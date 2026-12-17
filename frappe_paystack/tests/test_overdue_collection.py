"""Charging overdue invoices and orders to a card that agreed to it (spec 007 Phase 2)."""

from unittest.mock import patch

import frappe
from frappe.utils import add_days, now_datetime, today

from frappe_paystack.tests.factories import TEST_COMPANY, PaymentLogFactory, cleanup_doc
from frappe_paystack.tests.test_invoice_emails import InvoiceEmailTestCase
from frappe_paystack.utils import overdue_collection as overdue
from frappe_paystack.utils.invoice_emails import render_overdue_notice

CHARGE = "frappe_paystack.utils.overdue_collection.charge_saved_card"


class TestOverdueCollection(InvoiceEmailTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.make_overdue(self.invoice)
        # Start with no log: the link made at submit would be days old, and a leftover one would claim it.
        frappe.db.delete("Paystack Payment Log", {"linked_docname": self.invoice})

    def make_overdue(self, invoice: str, days: int = 3) -> None:
        frappe.db.set_value("Sales Invoice", invoice, "due_date", add_days(today(), -days))

    def give_covering_card(self) -> str:
        return self.give_card(consent=True)

    def run_job(self) -> list:
        with patch.object(overdue, "auto_charge_companies", return_value=[TEST_COMPANY]), patch(
            CHARGE, return_value="LOG"
        ) as charge, patch("frappe_paystack.utils.overdue_collection.send_recorded_email") as mail, patch(
            "frappe.attach_print", return_value={}
        ):
            self.charge, self.mail = charge, mail
            overdue.collect_overdue_payments()
        return charge.call_args_list

    def test_overdue_documents_list_oldest_first(self):
        frappe.db.set_value("Sales Order", self.order, "delivery_date", add_days(today(), -10))
        names = overdue.get_overdue_documents(TEST_COMPANY)

        self.assertLess(names.index(("Sales Order", self.order)), names.index(("Sales Invoice", self.invoice)))

    def test_a_subscription_invoice_is_left_to_the_subscription_job(self):
        frappe.db.set_value("Sales Invoice", self.invoice, "subscription", "_Test Subscription")

        self.assertNotIn(("Sales Invoice", self.invoice), overdue.get_overdue_documents(TEST_COMPANY))

    def test_an_invoice_not_yet_due_is_not_listed(self):
        frappe.db.set_value("Sales Invoice", self.invoice, "due_date", today())

        self.assertNotIn(("Sales Invoice", self.invoice), overdue.get_overdue_documents(TEST_COMPANY))

    def test_the_first_run_sends_the_notice_and_charges_nothing(self):
        self.give_covering_card()
        with patch.object(overdue, "get_overdue_documents", return_value=[("Sales Invoice", self.invoice)]):
            calls = self.run_job()

        self.assertEqual(calls, [])
        self.assertEqual(self.mail.call_count, 1)
        self.assertIn("overdue", self.mail.call_args.kwargs["message"])
        self.assertIn(self.invoice, self.mail.call_args.kwargs["subject"])
        # A notice carries no PDF (spec 061 Decision 35)
        self.assertIsNone(self.mail.call_args.kwargs.get("attachments"))
        self.assertNotIn("attached to this email", self.mail.call_args.kwargs["message"])

    def test_a_later_run_charges_the_card(self):
        card = self.give_covering_card()
        self.record_notice(days_ago=1)
        with patch.object(overdue, "get_overdue_documents", return_value=[("Sales Invoice", self.invoice)]):
            calls = self.run_job()

        self.assertEqual(calls[0].args, ("Sales Invoice", self.invoice, card))
        self.assertEqual(self.mail.call_count, 0)

    def test_the_run_that_sent_the_notice_does_not_charge(self):
        self.give_covering_card()
        self.record_notice(days_ago=0)
        with patch.object(overdue, "get_overdue_documents", return_value=[("Sales Invoice", self.invoice)]):
            self.assertEqual(self.run_job(), [])

    def test_a_card_without_consent_is_not_charged(self):
        self.give_card(consent=False)
        self.record_notice(days_ago=1)
        with patch.object(overdue, "get_overdue_documents", return_value=[("Sales Invoice", self.invoice)]):
            self.assertEqual(self.run_job(), [])
        self.assertEqual(self.mail.call_count, 0)

    def test_an_earlier_consent_covers_overdue_documents(self):
        """Consents from before the overdue wording (the spec 006 backfill) count (owner, 2026-12-01)."""
        card = self.give_card(consent=True)
        frappe.db.set_value("Paystack Customer Authorization", card, "consent_text", "You agree to monthly charges.")
        self.assertEqual(overdue.get_overdue_card(frappe.get_doc("Sales Invoice", self.invoice)), card)

    def test_the_look_back_window_is_a_setting_that_defaults_to_60_days(self):
        self.assertEqual(frappe.db.get_value("Paystack Gateway Setting", self.gateway, "collection_lookback_days"), 60)
        frappe.db.set_value("Sales Invoice", self.invoice, "due_date", add_days(today(), -50))
        self.assertIn(("Sales Invoice", self.invoice), overdue.get_overdue_documents(TEST_COMPANY))

        frappe.db.set_value("Paystack Gateway Setting", self.gateway, "collection_lookback_days", 30)
        self.assertNotIn(("Sales Invoice", self.invoice), overdue.get_overdue_documents(TEST_COMPANY))

    def test_a_commercial_customer_is_never_charged(self):
        self.give_covering_card()
        self.make_commercial()
        self.record_notice(days_ago=1)
        with patch.object(overdue, "get_overdue_documents", return_value=[("Sales Invoice", self.invoice)]):
            self.assertEqual(self.run_job(), [])

    def test_an_invoice_with_a_charge_in_flight_is_skipped(self):
        card = self.give_covering_card()
        self.record_notice(days_ago=1)
        log = PaymentLogFactory.create(linked_docname=self.invoice, amount=1000)
        self.addCleanup(frappe.db.delete, "Paystack Payment Log", {"name": log})
        # A charge already sent to Paystack: a Pending log with the card on it.
        frappe.db.set_value("Paystack Payment Log", log, "customer_authorization", card)
        with patch.object(overdue, "get_overdue_documents", return_value=[("Sales Invoice", self.invoice)]):
            self.assertEqual(self.run_job(), [])

    def test_a_declined_card_skips_the_customers_later_documents(self):
        self.give_covering_card()
        with patch.object(overdue, "auto_charge_companies", return_value=[TEST_COMPANY]), patch.object(
            overdue,
            "get_overdue_documents",
            return_value=[("Sales Invoice", self.invoice), ("Sales Invoice", self.invoice)],
        ), patch.object(overdue, "collect_overdue_document", side_effect=Exception("declined")) as collect:
            overdue.collect_overdue_payments()

        self.assertEqual(collect.call_count, 1)

    def test_an_order_is_listed_only_when_overdue_and_nothing_is_billed(self):
        frappe.db.set_value("Sales Order", self.order, "delivery_date", add_days(today(), -2))
        self.assertIn(("Sales Order", self.order), overdue.get_overdue_documents(TEST_COMPANY))

        frappe.db.set_value("Sales Order", self.order, "per_billed", 50)
        self.assertNotIn(("Sales Order", self.order), overdue.get_overdue_documents(TEST_COMPANY))

    def test_the_notice_renders_for_an_order_and_an_invoice(self):
        card = self.give_covering_card()
        for doctype, name, word in (("Sales Invoice", self.invoice, "invoice"), ("Sales Order", self.order, "order")):
            doc = frappe.get_doc(doctype, name)
            html = render_overdue_notice(doc, card, charge_date=add_days(today(), 1))

            self.assertIn(f"Your {word} below is overdue", html)
            self.assertIn("at 12:00", html)
            self.assertNotIn("Pay Now", html)

    def record_notice(self, days_ago: int) -> None:
        communication = frappe.get_doc(
            {
                "doctype": "Communication",
                "communication_type": "Automated Message",
                "subject": overdue.NOTICE_SUBJECT.format(self.invoice),
                "reference_doctype": "Sales Invoice",
                "reference_name": self.invoice,
                "content": "notice",
            }
        ).insert(ignore_permissions=True)
        frappe.db.set_value("Communication", communication.name, "creation", add_days(now_datetime(), -days_ago))
        self.addCleanup(cleanup_doc, "Communication", communication.name)
