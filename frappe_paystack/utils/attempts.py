"""
One Paystack reference for each payment attempt on a Payment Log.

Paystack refuses a reference it has seen before, so a customer who closed the
Paystack window, or whose card was declined, could never pay that link again.
Before each attempt the last reference is checked with Paystack: paid means
the payment is settled here as the webhook would, and no second charge is
made; failed or abandoned means the next attempt gets a new reference. The
log name stays in metadata.reference, which is how the webhook finds the log.
"""

from typing import Any, Optional

import frappe
from frappe import _

LOG_DOCTYPE = "Paystack Payment Log"

# Paystack statuses after which the same money can be tried again.
RETRYABLE_STATUSES = ("failed", "abandoned")
PAID_STATUS = "success"


class PaymentInProgress(frappe.ValidationError):
    pass


def paystack_transaction(company: str, reference: str) -> Optional[dict]:
    """Return what Paystack knows about a reference, or None when it never saw it."""
    import requests

    from frappe_paystack.utils.reconciliation import ReconciliationEngine

    try:
        return ReconciliationEngine(company).verify_reference(reference)
    except requests.HTTPError as error:
        # Verify answers 400 "Transaction reference not found" for a reference it was never sent.
        if is_unknown_reference(error.response):
            return None
        raise


def is_unknown_reference(response: Any) -> bool:
    try:
        message = (response.json() or {}).get("message") or ""
    except ValueError:
        return False
    return response.status_code == 400 and "not found" in message.lower()


def next_reference(log_name: str, previous: str) -> str:
    """The log name first, then name-2, name-3 and so on."""
    if previous == log_name:
        return f"{log_name}-2"
    return f"{log_name}-{int(previous.rsplit('-', 1)[1]) + 1}"


def start_attempt(log: Any) -> dict:
    """
    Return {"paid": 1} when the last attempt was paid at Paystack, else {"reference": <new reference>}.

    The caller holds a lock on the log, so two attempts cannot start at once.
    """
    previous = log.payment_reference or log.name
    transaction = paystack_transaction(log.company, previous)
    if not transaction:
        reference = previous
    elif transaction.get("status") == PAID_STATUS:
        settle_paid_attempt(log, transaction)
        return {"paid": 1}
    elif transaction.get("status") in RETRYABLE_STATUSES:
        reference = next_reference(log.name, previous)
    else:
        frappe.throw(
            _("A payment for this is still being processed. Try again in a few minutes."), PaymentInProgress
        )

    # Touches the log, so the job leaves a link the customer is paying right now
    frappe.db.set_value(LOG_DOCTYPE, log.name, "payment_reference", reference)
    return {"reference": reference}


def settle_paid_attempt(log: Any, transaction: dict) -> None:
    """Book a payment Paystack took whose webhook never arrived, the way the webhook would."""
    from frappe_paystack.api import process_charge_webhook_event

    process_charge_webhook_event({"event": "charge.success", "data": transaction}, log.company)


# Payment Request statuses that still ask for money.
OPEN_REQUEST_STATUSES = ("Requested", "Initiated", "Partially Paid")


def open_requests(doc: Any) -> list:
    return frappe.get_all(
        "Payment Request",
        filters={
            "reference_doctype": doc.doctype,
            "reference_name": doc.name,
            "docstatus": 1,
            "status": ["in", OPEN_REQUEST_STATUSES],
        },
        fields=["name", "grand_total", "status"],
    )


def pending_logs(request: str) -> list:
    return frappe.get_all(
        LOG_DOCTYPE,
        filters={"payment_request": request, "status": "Pending"},
        fields=["name", "company", "payment_reference"],
    )


def last_transaction(log: Any) -> Optional[dict]:
    return paystack_transaction(log.company, log.payment_reference or log.name)


def settle_paid_requests(doc: Any) -> None:
    """Book every open request's payment that Paystack took but whose webhook never arrived."""
    for request in open_requests(doc):
        for log in pending_logs(request.name):
            transaction = last_transaction(log)
            if transaction and transaction.get("status") == PAID_STATUS:
                settle_paid_attempt(log, transaction)


def is_retirable(request: Any) -> bool:
    """A request nobody is paying right now: no pending log has a payment Paystack is still processing."""
    for log in pending_logs(request.name):
        transaction = last_transaction(log)
        if transaction and transaction.get("status") not in RETRYABLE_STATUSES:
            return False
    return request.status == "Requested"


def retire_request(request: str) -> None:
    """Cancel the request and close its links, so an old link cannot take money nothing would book."""
    frappe.get_doc("Payment Request", request).cancel()
    for log in pending_logs(request):
        frappe.db.set_value(LOG_DOCTYPE, log.name, "expires_at", frappe.utils.now_datetime(), update_modified=False)


def tidy_open_requests(doc: Any, amount: float) -> None:
    """
    Before a customer's link for the whole amount is made: settle what Paystack already took, and
    retire open requests for another amount. ERPNext takes open requests off what is left to request,
    so a stale one would make the new link bill too little, or refuse to make one at all.
    """
    settle_paid_requests(doc)
    for request in open_requests(doc):
        if abs(float(request.grand_total) - float(amount)) > 0.005 and is_retirable(request):
            retire_request(request.name)
