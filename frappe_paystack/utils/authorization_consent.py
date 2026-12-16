"""
Carrying the recurring consent a Payment Log recorded onto the saved card.

The card is what gets charged, so the card answers whether the customer agreed.
Cards saved before the card held consent are filled in from the logs that saved them.
"""

from collections import defaultdict

import frappe

from frappe_paystack.frappe_paystack.doctype.paystack_customer_authorization import (
    paystack_customer_authorization as authorizations,
)

AUTHORIZATION_DOCTYPE = authorizations.AUTHORIZATION_DOCTYPE
CONSENT_FIELDS = authorizations.CONSENT_FIELDS

PAYMENT_LOG = "Paystack Payment Log"

# Payment Log statuses that mean the card was captured.
CAPTURED_STATUSES = ("Processed", "Completed", "Partially Refunded", "Refunded")


def customer_of(log: dict) -> str | None:
    """Return the customer a log's payment was for; a card check is linked to the customer itself."""
    if log.linked_doctype == "Customer":
        return log.linked_docname
    return frappe.db.get_value(log.linked_doctype, log.linked_docname, "customer")


def logs_by_customer() -> dict:
    """Return the captured card-saving logs, newest first, grouped by customer."""
    logs = frappe.get_all(
        PAYMENT_LOG,
        filters={"save_card": 1, "status": ["in", list(CAPTURED_STATUSES)]},
        fields=["linked_doctype", "linked_docname", *CONSENT_FIELDS],
        order_by="creation desc",
    )
    grouped = defaultdict(list)
    for log in logs:
        customer = customer_of(log)
        if customer:
            grouped[customer].append(log)
    return grouped


def consenting_log(logs: list) -> dict | None:
    """
    Return the newest log if it proves the customer agreed, or None.

    The customer's active card is the one saved by their latest payment, and that
    payment's tick is what they agreed to. An older log without a tick must not
    outvote it.
    """
    if logs and logs[0].recurring_consent:
        return logs[0]
    return None


def backfill_consent() -> dict:
    """
    Give each card without consent the consent its customer's logs prove.

    Never removes consent, so running it twice changes nothing. Returns how many
    cards it consented and how many it left.
    """
    consented = left = 0
    for customer, logs in logs_by_customer().items():
        source = consenting_log(logs)
        cards = frappe.get_all(
            AUTHORIZATION_DOCTYPE,
            filters={"customer": customer, "recurring_consent": 0, "active": 1},
            pluck="name",
        )
        if not source:
            left += len(cards)
            continue
        for card in cards:
            frappe.db.set_value(
                AUTHORIZATION_DOCTYPE,
                card,
                {field: source.get(field) for field in CONSENT_FIELDS},
                update_modified=False,
            )
            consented += 1
    return {"consented": consented, "left": left}
