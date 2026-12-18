"""A Subscription's status follows its invoices the moment they are paid."""

from unittest.mock import patch

import frappe

from frappe_paystack.tests.factories import (
    ChargeableInvoiceFactory,
    SubscriptionFactory,
)
from frappe_paystack.tests.test_base import PaystackTestCase
from frappe_paystack.utils import subscription_status

SUBSCRIPTION = "Subscription"
SALES_INVOICE = "Sales Invoice"
CUSTOMER = "_Test Paystack Subscription Status Customer"


class TestSubscriptionStatus(PaystackTestCase):
    """refresh_subscription_status applies ERPNext's rule and saves only a change."""

    def setUp(self) -> None:
        super().setUp()
        self.subscription = SubscriptionFactory.create(customer=CUSTOMER)
        self.addCleanup(SubscriptionFactory.cleanup, self.subscription)
        self.invoice = ChargeableInvoiceFactory.create(customer=CUSTOMER, rate=1000)
        self.addCleanup(ChargeableInvoiceFactory.cleanup, self.invoice)
        frappe.db.set_value(SALES_INVOICE, self.invoice, "subscription", self.subscription)
        frappe.db.set_value(SUBSCRIPTION, self.subscription, "status", "Unpaid")

    def status(self) -> str:
        return frappe.db.get_value(SUBSCRIPTION, self.subscription, "status")

    def refresh(self) -> None:
        subscription_status.refresh_subscription_status(self.subscription, "Payment Entry", "ACC-PAY-1")

    def test_a_paid_invoice_makes_the_subscription_active_with_a_comment(self) -> None:
        frappe.db.set_value(SALES_INVOICE, self.invoice, "status", "Paid")

        self.refresh()

        self.assertEqual(self.status(), "Active")
        self.assertTrue(
            frappe.db.exists(
                "Comment", {"reference_doctype": SUBSCRIPTION, "reference_name": self.subscription}
            )
        )

    def test_an_invoice_still_owing_leaves_the_status(self) -> None:
        frappe.db.set_value(SALES_INVOICE, self.invoice, "status", "Unpaid")

        self.refresh()

        self.assertEqual(self.status(), "Unpaid")

    def test_a_cancelled_subscription_stays_cancelled(self) -> None:
        frappe.db.set_value(SUBSCRIPTION, self.subscription, "status", "Cancelled")
        frappe.db.set_value(SALES_INVOICE, self.invoice, "status", "Paid")

        self.refresh()

        self.assertEqual(self.status(), "Cancelled")

    def test_the_subscription_of_an_invoice_and_its_credit_note_original_is_found(self) -> None:
        self.assertEqual(
            subscription_status.subscriptions_for_invoices([self.invoice, None]), [self.subscription]
        )
        self.assertEqual(subscription_status.subscriptions_for_invoices([]), [])

    def test_an_invoice_without_a_subscription_queues_nothing(self) -> None:
        other = ChargeableInvoiceFactory.create(customer=CUSTOMER, rate=500)
        self.addCleanup(ChargeableInvoiceFactory.cleanup, other)

        with patch("frappe.enqueue") as enqueue:
            subscription_status.enqueue_refresh([other], frappe._dict(doctype="Payment Entry", name="PE-1"))

        enqueue.assert_not_called()

    def test_a_payment_entry_queues_a_refresh_after_the_commit(self) -> None:
        entry = frappe._dict(
            doctype="Payment Entry",
            name="PE-2",
            payment_type="Receive",
            references=[frappe._dict(reference_doctype=SALES_INVOICE, reference_name=self.invoice)],
        )

        with patch("frappe.enqueue") as enqueue:
            subscription_status.on_payment_entry_change(entry)

        self.assertEqual(enqueue.call_args.kwargs["subscription"], self.subscription)
        self.assertTrue(enqueue.call_args.kwargs["enqueue_after_commit"])

    def test_a_credit_note_queues_its_original_invoice_subscription(self) -> None:
        note = frappe._dict(doctype=SALES_INVOICE, name="CN-1", return_against=self.invoice)

        with patch("frappe.enqueue") as enqueue:
            subscription_status.on_sales_invoice_change(note)

        self.assertEqual(enqueue.call_args.kwargs["subscription"], self.subscription)

    def test_a_journal_entry_queues_the_invoices_it_settles(self) -> None:
        entry = frappe._dict(
            doctype="Journal Entry",
            name="JV-9",
            accounts=[frappe._dict(reference_type=SALES_INVOICE, reference_name=self.invoice)],
        )

        with patch("frappe.enqueue") as enqueue:
            subscription_status.on_journal_entry_change(entry)

        self.assertEqual(enqueue.call_args.kwargs["subscription"], self.subscription)

    def test_a_failed_refresh_goes_to_the_error_log_not_the_payment(self) -> None:
        with (
            patch("frappe.get_doc", side_effect=RuntimeError("boom")),
            patch("frappe.log_error") as log_error,
        ):
            self.refresh()

        self.assertIn("Paystack subscription status refresh failed", log_error.call_args.kwargs["title"])

    def test_the_hooks_are_registered(self) -> None:
        from frappe_paystack import hooks

        for doctype in ("Payment Entry", "Journal Entry"):
            self.assertIn("on_cancel", hooks.doc_events[doctype])
        self.assertIn("on_submit", hooks.doc_events[SALES_INVOICE])
