"""
Keep a Subscription's status in step with its invoices.

ERPNext recalculates a Subscription's status once a night, so a customer who pays at 13:00 stays
Unpaid until the next day. A document that changes what a subscription invoice owes queues a
refresh that runs ERPNext's own rule, set_subscription_status, a moment after the commit.
"""

from typing import Any

import frappe
from frappe import _

SALES_INVOICE = "Sales Invoice"


def enqueue_refresh(invoices: list, cause: Any) -> None:
    """Queue a status refresh for each subscription the invoices belong to, after the commit."""
    for subscription in subscriptions_for_invoices(invoices):
        frappe.enqueue(
            "frappe_paystack.utils.subscription_status.refresh_subscription_status",
            queue="short",
            enqueue_after_commit=True,
            subscription=subscription,
            cause_doctype=cause.doctype,
            cause_name=cause.name,
        )


def subscriptions_for_invoices(invoices: list) -> list:
    """Return the distinct subscriptions named on these Sales Invoices."""
    names = [name for name in set(invoices) if name]
    if not names:
        return []
    subscriptions = frappe.get_all(SALES_INVOICE, filters={"name": ["in", names]}, pluck="subscription")
    return sorted({subscription for subscription in subscriptions if subscription})


def on_payment_entry_change(doc: Any, method: str | None = None) -> None:
    """A payment received, or cancelled, changes what its invoices owe."""
    if doc.payment_type != "Receive":
        return
    enqueue_refresh(
        [row.reference_name for row in doc.get("references") or [] if row.reference_doctype == SALES_INVOICE],
        doc,
    )


def on_journal_entry_change(doc: Any, method: str | None = None) -> None:
    """A journal entry that settles an invoice changes what it owes."""
    enqueue_refresh(
        [row.reference_name for row in doc.get("accounts") or [] if row.reference_type == SALES_INVOICE], doc
    )


def on_sales_invoice_change(doc: Any, method: str | None = None) -> None:
    """A credit note changes what its original invoice owes, and a cancelled invoice stops being open."""
    enqueue_refresh([doc.name, doc.get("return_against")], doc)


def refresh_subscription_status(subscription: str, cause_doctype: str, cause_name: str) -> None:
    """Apply ERPNext's status rule and save the status only when it changed, with a comment saying why."""
    try:
        record = frappe.get_doc("Subscription", subscription)
        old_status = record.status
        record.set_subscription_status()
        if record.status == old_status:
            return
        record.db_set("status", record.status)
        record.add_comment(
            "Comment",
            _("Status changed from {0} to {1} because of {2} {3}.").format(
                old_status, record.status, cause_doctype, cause_name
            ),
        )
    except Exception:
        frappe.log_error(title=f"Paystack subscription status refresh failed: {subscription}")
