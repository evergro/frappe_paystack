"""
Stop a Paystack link that can no longer be paid.

A customer who pays by bank transfer or cash after we sent a link leaves its Payment Request open
and its Payment Log Pending. When the document has nothing outstanding or is cancelled, or the
request is cancelled, the open request is cancelled and the unpaid logs are deleted. A log is
deleted only when Paystack confirms no payment is on its last attempt, so money is never lost.
"""

from typing import Any

import frappe
from frappe import _
from frappe.utils import flt

from frappe_paystack.utils.attempts import (
    LOG_DOCTYPE,
    OPEN_REQUEST_STATUSES,
    RETRYABLE_STATUSES,
    is_retirable,
    last_transaction,
    open_requests,
    retire_request,
    settle_paid_requests,
)

LINKED_DOCTYPES = ("Sales Invoice", "Sales Order")


def enqueue_removal(doctype: str, name: str) -> None:
    """Check a document's links after the current transaction commits, so Paystack never slows a save."""
    if doctype not in LINKED_DOCTYPES or frappe.flags.removing_unpaid_links:
        return
    frappe.enqueue(
        "frappe_paystack.utils.stale_links.remove_unpaid_links",
        queue="short",
        enqueue_after_commit=True,
        doctype=doctype,
        name=name,
    )


def on_payment_entry_submit(doc: Any, method: str | None = None) -> None:
    """Check every invoice and order a received payment is allocated to."""
    if doc.payment_type != "Receive":
        return
    for reference in doc.get("references") or []:
        enqueue_removal(reference.reference_doctype, reference.reference_name)


def on_payment_request_cancel(doc: Any, method: str | None = None) -> None:
    """Check the document a cancelled request billed."""
    enqueue_removal(doc.reference_doctype, doc.reference_name)


def on_document_cancel(doc: Any, method: str | None = None) -> None:
    """Check a cancelled invoice or order."""
    enqueue_removal(doc.doctype, doc.name)


def has_nothing_outstanding(doc: Any) -> bool:
    """Return whether the document is cancelled or has nothing left to pay."""
    from frappe_paystack.api import get_payable_amount

    return doc.docstatus == 2 or flt(get_payable_amount(doc)) <= 0


def is_request_open(request: str | None) -> bool:
    """Return whether a Payment Request still asks for money."""
    if not request:
        return False
    docstatus, status = frappe.db.get_value("Payment Request", request, ["docstatus", "status"]) or (2, "")
    return docstatus == 1 and status in OPEN_REQUEST_STATUSES


def unpaid_logs(doc: Any, is_closed: bool) -> list:
    """Return Pending logs for the document that carry no capture and whose link is dead."""
    logs = frappe.get_all(
        LOG_DOCTYPE,
        filters={
            "linked_doctype": doc.doctype,
            "linked_docname": doc.name,
            "status": "Pending",
            "payment_entry": ["is", "not set"],
        },
        fields=["name", "company", "payment_reference", "payment_request", "amount_paid"],
    )
    return [
        log
        for log in logs
        if not flt(log.amount_paid)
        and (is_closed or (log.payment_request and not is_request_open(log.payment_request)))
    ]


def has_payment_on_last_attempt(log: Any) -> bool:
    """Return whether Paystack holds a payment, or is still processing one, on the log's last attempt."""
    transaction = last_transaction(log)
    return bool(transaction) and transaction.get("status") not in RETRYABLE_STATUSES


def delete_unpaid_logs(logs: list) -> list:
    """Delete the logs Paystack holds no payment for, and return their names."""
    removed = []
    for log in logs:
        if has_payment_on_last_attempt(log):
            continue
        frappe.delete_doc(LOG_DOCTYPE, log.name, ignore_permissions=True, force=True)
        removed.append(log.name)
    return removed


def retire_idle_requests(doc: Any) -> list:
    """Cancel the open requests nobody is paying, and return their names."""
    retired = []
    for request in open_requests(doc):
        if is_retirable(request):
            retire_request(request.name)
            retired.append(request.name)
    return retired


def remove_unpaid_links(doctype: str, name: str) -> dict:
    """Cancel a paid or cancelled document's idle requests and delete its unpaid logs."""
    if not frappe.db.exists(doctype, name):
        return {}
    doc = frappe.get_doc(doctype, name)
    is_closed = has_nothing_outstanding(doc)
    if not is_closed and not unpaid_logs(doc, is_closed):
        return {}

    frappe.flags.removing_unpaid_links = True
    try:
        retired = []
        if is_closed:
            settle_paid_requests(doc)
            retired = retire_idle_requests(doc)
        removed = delete_unpaid_logs(unpaid_logs(doc, is_closed))
    finally:
        frappe.flags.removing_unpaid_links = False

    if retired or removed:
        doc.add_comment("Comment", comment_text(retired, removed))
    return {"retired": retired, "removed": removed}


def comment_text(retired: list, removed: list) -> str:
    """Say what stopped, for the timeline of the document."""
    return _("Paystack link stopped. Payment Requests cancelled: {0}. Payment Logs deleted: {1}.").format(
        ", ".join(retired) or _("none"), ", ".join(removed) or _("none")
    )


def remove_all_unpaid_links() -> None:
    """Daily: run the same check on every document that still has a Pending log."""
    documents = frappe.get_all(
        LOG_DOCTYPE,
        filters={"status": "Pending", "linked_doctype": ["in", list(LINKED_DOCTYPES)]},
        fields=["linked_doctype", "linked_docname"],
        group_by="linked_doctype, linked_docname",
        order_by=None,
    )
    for document in documents:
        try:
            remove_unpaid_links(document.linked_doctype, document.linked_docname)
        except Exception:
            frappe.log_error(title=f"Paystack stale link check failed: {document.linked_docname}")
