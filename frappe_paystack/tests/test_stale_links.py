"""A Paystack link stops working when its document is paid another way or cancelled."""

from unittest.mock import patch

import frappe

from frappe_paystack.api import create_payment_link
from frappe_paystack.tests.factories import (
    VALIDATE_PAYMENT_PATCH_TARGET,
    ChargeableInvoiceFactory,
    GatewaySettingFactory,
    PaymentLogFactory,
)
from frappe_paystack.tests.test_base import PaystackTestCase
from frappe_paystack.utils import stale_links

PAYMENT_LOG = "Paystack Payment Log"
PAYMENT_REQUEST = "Payment Request"
SALES_INVOICE = "Sales Invoice"
CUSTOMER = "_Test Paystack Stale Link Customer"

TRANSACTION = "frappe_paystack.utils.attempts.paystack_transaction"
SETTLE = "frappe_paystack.utils.attempts.settle_paid_attempt"


class TestStaleLinks(PaystackTestCase):
    """remove_unpaid_links cancels idle requests and deletes only logs that hold no money."""

    def setUp(self) -> None:
        super().setUp()
        self.gateway = GatewaySettingFactory.create()
        self.addCleanup(GatewaySettingFactory.cleanup, self.gateway)
        self.invoice = ChargeableInvoiceFactory.create(customer=CUSTOMER, rate=2000)
        self.addCleanup(ChargeableInvoiceFactory.cleanup, self.invoice)
        with patch(
            VALIDATE_PAYMENT_PATCH_TARGET, return_value={"status": True, "data": {"status": "success"}}
        ):
            url = create_payment_link(SALES_INVOICE, self.invoice)
        self.log = url.rsplit("/", 1)[-1]
        self.addCleanup(PaymentLogFactory.cleanup, self.log)
        self.request = frappe.db.get_value(PAYMENT_LOG, self.log, "payment_request")

    def pay_invoice_another_way(self) -> None:
        """Clear the invoice's balance the way a bank transfer would."""
        frappe.db.set_value(SALES_INVOICE, self.invoice, "outstanding_amount", 0)

    def remove(self, transaction: dict | None) -> dict:
        with patch(TRANSACTION, return_value=transaction):
            return stale_links.remove_unpaid_links(SALES_INVOICE, self.invoice)

    def test_a_paid_invoice_loses_its_request_and_log(self) -> None:
        self.pay_invoice_another_way()

        result = self.remove(None)

        self.assertEqual(result["retired"], [self.request])
        self.assertFalse(frappe.db.exists(PAYMENT_LOG, self.log))
        self.assertEqual(frappe.db.get_value(PAYMENT_REQUEST, self.request, "docstatus"), 2)
        self.assertTrue(
            frappe.db.exists("Comment", {"reference_doctype": SALES_INVOICE, "reference_name": self.invoice})
        )

    def test_a_part_payment_leaves_the_link(self) -> None:
        frappe.db.set_value(SALES_INVOICE, self.invoice, "outstanding_amount", 500)

        self.assertEqual(self.remove(None), {})

        self.assertTrue(frappe.db.exists(PAYMENT_LOG, self.log))
        self.assertEqual(frappe.db.get_value(PAYMENT_REQUEST, self.request, "docstatus"), 1)

    def test_a_payment_paystack_took_is_booked_not_deleted(self) -> None:
        self.pay_invoice_another_way()

        with patch(SETTLE) as settle:
            self.remove({"status": "success"})

        settle.assert_called_once()
        self.assertTrue(frappe.db.exists(PAYMENT_LOG, self.log))

    def test_a_payment_still_processing_is_kept(self) -> None:
        self.pay_invoice_another_way()

        self.remove({"status": "ongoing"})

        self.assertTrue(frappe.db.exists(PAYMENT_LOG, self.log))
        self.assertEqual(frappe.db.get_value(PAYMENT_REQUEST, self.request, "docstatus"), 1)

    def test_an_abandoned_attempt_does_not_keep_the_log(self) -> None:
        self.pay_invoice_another_way()

        self.remove({"status": "abandoned"})

        self.assertFalse(frappe.db.exists(PAYMENT_LOG, self.log))

    def test_a_log_holding_a_payment_entry_is_never_deleted(self) -> None:
        self.pay_invoice_another_way()
        frappe.db.set_value(PAYMENT_LOG, self.log, "payment_entry", "ACC-PAY-KEPT")

        self.remove(None)

        self.assertTrue(frappe.db.exists(PAYMENT_LOG, self.log))

    def test_a_cancelled_request_takes_its_log_with_it(self) -> None:
        frappe.get_doc(PAYMENT_REQUEST, self.request).cancel()

        result = self.remove(None)

        self.assertEqual(result["removed"], [self.log])
        self.assertFalse(frappe.db.exists(PAYMENT_LOG, self.log))

    def test_a_paystack_error_deletes_nothing(self) -> None:
        self.pay_invoice_another_way()

        with patch(TRANSACTION, side_effect=RuntimeError("Paystack down")):
            with self.assertRaises(RuntimeError):
                stale_links.remove_unpaid_links(SALES_INVOICE, self.invoice)

        self.assertTrue(frappe.db.exists(PAYMENT_LOG, self.log))


class TestStaleLinkTriggers(PaystackTestCase):
    """The hooks queue the check for each document a payment or cancellation touches."""

    def test_a_received_payment_queues_each_invoice_and_order(self) -> None:
        entry = frappe._dict(
            payment_type="Receive",
            references=[
                frappe._dict(reference_doctype=SALES_INVOICE, reference_name="IN-1"),
                frappe._dict(reference_doctype="Sales Order", reference_name="SO-1"),
                frappe._dict(reference_doctype="Journal Entry", reference_name="JV-1"),
            ],
        )

        with patch("frappe.enqueue") as enqueue:
            stale_links.on_payment_entry_submit(entry)

        names = [call.kwargs["name"] for call in enqueue.call_args_list]
        self.assertEqual(names, ["IN-1", "SO-1"])

    def test_a_payment_made_out_queues_nothing(self) -> None:
        entry = frappe._dict(
            payment_type="Pay",
            references=[frappe._dict(reference_doctype=SALES_INVOICE, reference_name="IN-1")],
        )

        with patch("frappe.enqueue") as enqueue:
            stale_links.on_payment_entry_submit(entry)

        enqueue.assert_not_called()

    def test_cancelling_a_request_queues_its_document(self) -> None:
        request = frappe._dict(reference_doctype=SALES_INVOICE, reference_name="IN-2")

        with patch("frappe.enqueue") as enqueue:
            stale_links.on_payment_request_cancel(request)

        self.assertEqual(enqueue.call_args.kwargs["name"], "IN-2")
        self.assertTrue(enqueue.call_args.kwargs["enqueue_after_commit"])

    def test_the_hooks_are_registered(self) -> None:
        from frappe_paystack import hooks

        self.assertIn("Payment Entry", hooks.doc_events)
        self.assertIn("Payment Request", hooks.doc_events)
        self.assertIn("on_cancel", hooks.doc_events[SALES_INVOICE])
        self.assertIn(
            "frappe_paystack.utils.stale_links.remove_all_unpaid_links", hooks.scheduler_events["daily_long"]
        )

    def test_the_daily_job_checks_each_document_with_a_pending_log(self) -> None:
        documents = [frappe._dict(linked_doctype=SALES_INVOICE, linked_docname="IN-3")]

        with (
            patch("frappe.get_all", return_value=documents),
            patch("frappe_paystack.utils.stale_links.remove_unpaid_links") as remove,
        ):
            stale_links.remove_all_unpaid_links()

        remove.assert_called_once_with(SALES_INVOICE, "IN-3")
