"""
Charging overdue invoices and orders to a card whose customer agreed to it (spec 007).

The customer gets a card notice first. The notice goes out the first time the job finds
the document overdue, and the charge follows on a later run.
"""

from typing import Any

import frappe
from frappe import _
from frappe.utils import (
    add_days,
    add_to_date,
    get_datetime,
    getdate,
    now_datetime,
    nowdate,
)

from frappe_paystack.api import charge_saved_card, get_payable_amount
from frappe_paystack.frappe_paystack.doctype.paystack_customer_authorization import (
    paystack_customer_authorization as authorizations,
)
from frappe_paystack.utils import log_error_for
from frappe_paystack.utils.attempts import PaymentInProgress
from frappe_paystack.utils.customer_kind import is_commercial
from frappe_paystack.utils.reminder_notices import CARD_NOTICE_METHOD, set_recipient
from frappe_paystack.utils.subscription import (
    COLLECTABLE_STATUSES,
    PAYMENT_LOG,
    SALES_INVOICE,
    auto_charge_companies,
    get_lookback_days,
)

SALES_ORDER = "Sales Order"
COMMUNICATION = "Communication"
NOTICE_SUBJECT = "Your card will be charged | {0}"
NOTICE_MARKER = "Card charge notice sent"

# Sales Order statuses that still wait for the work and the bill.
CHARGEABLE_ORDER_STATUSES = ("To Deliver and Bill", "To Bill")

# Log statuses that mean money moved, or is moving, for the document.
SETTLED_LOG_STATUSES = ("Processed", "Needs Attention", "Completed", "Partially Refunded", "Refunded")

# A pay link opened this recently may be in the customer's hands right now.
LINK_IN_USE_MINUTES = 60


def get_overdue_documents(company: str) -> list[tuple[str, str]]:
    """Return (doctype, name) pairs for the company's overdue invoices and orders, oldest first."""
    today = nowdate()
    first_day = add_days(today, -get_lookback_days(company) + 1)
    invoices = frappe.get_all(
        SALES_INVOICE,
        filters={
            "company": company,
            "docstatus": 1,
            "subscription": ["is", "not set"],
            "is_return": 0,
            "status": ["in", list(COLLECTABLE_STATUSES)],
            "outstanding_amount": [">", 0],
            "due_date": ["between", [first_day, add_days(today, -1)]],
        },
        fields=["name", "due_date as due"],
        order_by="due_date asc, name asc",
    )
    orders = frappe.get_all(
        SALES_ORDER,
        filters={
            "company": company,
            "docstatus": 1,
            "status": ["in", list(CHARGEABLE_ORDER_STATUSES)],
            "per_billed": 0,
            "delivery_date": ["between", [first_day, add_days(today, -1)]],
        },
        fields=["name", "delivery_date as due"],
        order_by="delivery_date asc, name asc",
    )
    rows = [(row.due, SALES_INVOICE, row.name) for row in invoices]
    rows += [(row.due, SALES_ORDER, row.name) for row in orders]
    return [(doctype, name) for _due, doctype, name in sorted(rows)]


def get_overdue_card(doc: Any) -> str | None:
    """Return the newest consented card, never for a commercial customer."""
    if is_commercial(doc.customer, doc.company):
        return None

    cards = authorizations.usable_authorizations(
        doc.customer,
        doc.company,
        has_recurring_consent=True,
    )
    return cards[0].name if cards else None


def is_collection_claimed(doctype: str, name: str) -> bool:
    """Report whether the document was paid, is being charged, or has a link in use."""
    logs = frappe.get_all(
        PAYMENT_LOG,
        filters={"linked_doctype": doctype, "linked_docname": name, "status": ["in", [*SETTLED_LOG_STATUSES, "Pending"]]},
        fields=["status", "customer_authorization", "modified"],
    )
    recent = add_to_date(now_datetime(), minutes=-LINK_IN_USE_MINUTES)
    return any(
        log.status in SETTLED_LOG_STATUSES or log.customer_authorization or get_datetime(log.modified) > recent
        for log in logs
    )


def get_notice_date(doctype: str, name: str):
    """Return the date the card notice went out for this document, or None."""
    marker = {"comment_type": "Info", "reference_doctype": doctype, "reference_name": name}
    # A notice sent before it was a Notification left only its Communication, found by the old subject
    legacy = {"reference_doctype": doctype, "reference_name": name, "subject": NOTICE_SUBJECT.format(name)}
    dates = [
        frappe.db.get_value("Comment", {**marker, "content": NOTICE_MARKER}, "creation", order_by="creation asc"),
        frappe.db.get_value(COMMUNICATION, legacy, "creation", order_by="creation asc"),
    ]
    return min((getdate(date) for date in dates if date), default=None)


def send_overdue_notice(doc: Any) -> None:
    """Run the card notice Notification, and note on the document that the customer was told.

    A Notification staff switched off sends nothing, so nothing is noted and nothing is charged."""
    from frappe_paystack.utils.customer_emails import customer_email

    recipient = customer_email(doc)
    if not recipient:
        doc.add_comment("Comment", _("No card notice sent: the customer has no email address."))
        return

    filters = {"reference_doctype": doc.doctype, "reference_name": doc.name}
    sent_before = frappe.db.count(COMMUNICATION, filters)
    set_recipient(doc, recipient)
    doc.run_method(CARD_NOTICE_METHOD)
    if frappe.db.count(COMMUNICATION, filters) > sent_before:
        doc.add_comment("Info", NOTICE_MARKER)


def collect_overdue_document(doctype: str, name: str) -> str | None:
    """Notify, then charge, one overdue document. Returns the Payment Log when a charge was made."""
    doc = frappe.get_doc(doctype, name)
    card = get_overdue_card(doc)
    if not card or get_payable_amount(doc) <= 0 or is_collection_claimed(doctype, name):
        return None

    noticed_on = get_notice_date(doctype, name)
    if not noticed_on:
        send_overdue_notice(doc)
        return None
    if noticed_on >= getdate(nowdate()):
        return None

    return charge_saved_card(doctype, name, card)


def collect_overdue_payments() -> None:
    """
    Charge every overdue invoice and order of the opted-in companies, oldest first.

    After a declined charge the customer's later documents wait for another day.
    """
    declined_customers: set[str] = set()
    for company in auto_charge_companies():
        for doctype, name in get_overdue_documents(company):
            customer = frappe.db.get_value(doctype, name, "customer")
            if customer in declined_customers:
                continue
            try:
                collect_overdue_document(doctype, name)
            except PaymentInProgress:
                continue
            except Exception:  # noqa: BLE001 - one failed charge is logged and the run carries on
                declined_customers.add(customer)
                log_error_for(
                    title=f"Paystack overdue collection failed: {name}",
                    message=frappe.get_traceback(),
                    reference_doctype=doctype,
                    reference_name=name,
                )
