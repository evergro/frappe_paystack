"""
A charge to a saved card is recorded before it is sent, so it is never sent twice (spec 014).

The claim is the card on the Pending log, committed before Paystack is asked for money: a run that dies
half way leaves it behind, and no later run charges the document until Paystack has said what happened.
"""

from typing import Any

import frappe
from frappe.utils import add_to_date, now_datetime

from frappe_paystack.utils import log_error_for
from frappe_paystack.utils.attempts import (
    LOG_DOCTYPE,
    PAID_STATUS,
    RETRYABLE_STATUSES,
    last_transaction,
    settle_paid_attempt,
    start_attempt,
)

CHARGED_DOCTYPES = ("Sales Invoice", "Sales Order")

# Money taken and not booked yet, or a payment that may be.
UNBOOKED_STATUSES = ("Pending", "Processed", "Needs Attention")

# How long Paystack gets to answer before the job asks what became of a charge.
UNANSWERED_AFTER_MINUTES = 60


def has_unbooked_charge(doctype: str, name: str) -> bool:
    """Report whether a charge for the document is unanswered, or money for it waits to be booked."""
    logs = frappe.get_all(
        LOG_DOCTYPE,
        filters={
            "linked_doctype": doctype,
            "linked_docname": name,
            "status": ["in", list(UNBOOKED_STATUSES)],
        },
        fields=["status", "customer_authorization"],
    )
    return any(log.status != "Pending" or log.customer_authorization for log in logs)


def claim_charge(log: Any, card: str) -> str | None:
    """Commit that a charge is about to be sent, and return the reference to send it with.

    None means Paystack already took the log's last attempt, which is now booked."""
    was_sent = bool(log.payment_reference or log.authorization_url)
    log.db_set("customer_authorization", card)
    frappe.db.commit()  # nosemgrep - the claim must outlive this process
    reference = log.name
    if was_sent:
        try:
            attempt = start_attempt(log)
        except Exception:
            # Nothing was sent, so nothing is claimed
            log.db_set("customer_authorization", None)
            frappe.db.commit()  # nosemgrep - undoes the committed claim
            raise
        if attempt.get("paid"):
            return None
        reference = attempt["reference"]
    log.db_set("payment_reference", reference, update_modified=False)
    frappe.db.commit()  # nosemgrep - the reference Paystack is about to see must outlive this process
    return reference


def resolve_charge(log: Any) -> None:
    """Book an unanswered charge Paystack took, or mark it Failed when Paystack took no money."""
    transaction = last_transaction(log)
    if transaction and transaction.get("status") == PAID_STATUS:
        settle_paid_attempt(log, transaction)
    elif not transaction or transaction.get("status") in RETRYABLE_STATUSES:
        frappe.db.set_value(LOG_DOCTYPE, log.name, "status", "Failed")


def resolve_unanswered_charges(companies: list) -> None:
    """Ask Paystack about every charge it has not answered. A Failed one is collected again."""
    if not companies:
        return
    logs = frappe.get_all(
        LOG_DOCTYPE,
        filters={
            "company": ["in", companies],
            "linked_doctype": ["in", list(CHARGED_DOCTYPES)],
            "status": "Pending",
            "customer_authorization": ["is", "set"],
            "modified": ["<", add_to_date(now_datetime(), minutes=-UNANSWERED_AFTER_MINUTES)],
        },
        fields=["name", "company", "payment_reference"],
        order_by="modified asc",
    )
    for log in logs:
        try:
            resolve_charge(log)
        except Exception:  # noqa: BLE001 - it stays claimed, and the next run asks again
            log_error_for(
                title=f"Paystack unanswered charge not resolved: {log.name}",
                message=frappe.get_traceback(),
                reference_doctype=LOG_DOCTYPE,
                reference_name=log.name,
            )
        frappe.db.commit()  # nosemgrep - a scheduled job; each answer is kept
