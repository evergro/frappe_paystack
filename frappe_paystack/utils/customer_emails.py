"""
Payment Request emails for submitted invoices and orders.

ERPNext sends the email when the request is submitted: it renders the Payment
Gateway Account's Default Payment Request Message with `doc` and `payment_url`
and attaches the document's PDF.
"""

from typing import Any

import frappe
from frappe import _

from frappe_paystack.api import get_payable_amount
from frappe_paystack.utils import log_error_for
from frappe_paystack.utils.customer_kind import is_commercial
from frappe_paystack.utils.notification_settings import INVOICES, is_email_allowed
from frappe_paystack.utils.payment_request import (
    build_payment_request,
    open_payment_request,
)

GATEWAY_DOCTYPE = "Paystack Gateway Setting"
SALES_INVOICE = "Sales Invoice"
SALES_ORDER = "Sales Order"

# Which email a submitted document gets.
PAYMENT_LINK = "payment link"
CARD_NOTICE = "card notice"
PLAIN_INVOICE = "plain invoice"

# The Paystack Gateway Setting checkbox that switches each document's email on.
SWITCH_FIELDS = {
    SALES_INVOICE: "email_sales_invoice_payment_request",
    SALES_ORDER: "email_sales_order_payment_request",
}


def is_switched_on(doc: Any) -> bool:
    """Report whether the company's enabled gateway emails a payment request for this doctype."""
    if not doc.get("company"):
        return False
    return bool(
        frappe.db.get_value(
            GATEWAY_DOCTYPE,
            {"enabled": 1, "company": doc.company},
            SWITCH_FIELDS[doc.doctype],
        )
    )


def is_collected_by_saved_card(doc: Any) -> bool:
    """Report whether the subscription job will charge this invoice to a saved card."""
    from frappe_paystack.utils.subscription import (
        auto_charge_companies,
        collectable_card,
    )

    if (
        doc.doctype != SALES_INVOICE
        or not doc.get("subscription")
        or doc.company not in auto_charge_companies()
    ):
        return False
    return bool(collectable_card(doc))


def get_email_kind(doc: Any) -> str | None:
    """
    Return which email this submitted invoice or order gets, or None for no email.

    A commercial customer pays by EFT: the plain invoice, never a link. A customer whose
    saved card will be charged gets a notice of it, which is always sent because it tells
    them about a charge. Everyone else gets the payment link. The link and the plain invoice
    are skipped for a customer who turned invoice emails off in the portal.
    """
    if doc.get("is_return") or get_payable_amount(doc) <= 0:
        return None
    if not is_switched_on(doc):
        return None
    if is_commercial(doc.get("customer"), doc.company):
        kind = PLAIN_INVOICE if doc.doctype == SALES_INVOICE else None
    else:
        kind = CARD_NOTICE if is_collected_by_saved_card(doc) else PAYMENT_LINK
    if kind in (PAYMENT_LINK, PLAIN_INVOICE) and not is_email_allowed(doc.get("customer"), INVOICES):
        return None
    return kind


def is_payment_request_email_due(doc: Any) -> bool:
    """Report whether this submitted invoice or order should email the customer a Paystack link."""
    return get_email_kind(doc) == PAYMENT_LINK


def queue_payment_request_email(doc: Any, method: str | None = None) -> None:
    """Send the customer's email once the submit commits, so a mail error never blocks it."""
    kind = get_email_kind(doc)
    if not kind:
        return

    job = "send_payment_request_email" if kind == PAYMENT_LINK else "send_invoice_notice"
    module = "customer_emails" if kind == PAYMENT_LINK else "invoice_emails"
    frappe.enqueue(
        f"frappe_paystack.utils.{module}.{job}",
        queue="short",
        job_id=f"paystack_{kind.replace(' ', '_')}_email::{doc.doctype}::{doc.name}",
        deduplicate=True,
        enqueue_after_commit=True,
        doctype=doc.doctype,
        name=doc.name,
    )


def send_payment_request_email(doctype: str, name: str) -> None:
    """Submit an emailed Payment Request for the document, logging a failure against it."""
    savepoint = "payment_request_email"
    frappe.db.savepoint(savepoint)
    try:
        doc = frappe.get_doc(doctype, name)
        # The job runs after the submit; the document may have been paid or switched off since.
        if not is_payment_request_email_due(doc):
            return
        amount = get_payable_amount(doc)
        # An open request was already emailed; staff resend it from the request.
        if open_payment_request(doc, amount):
            return

        recipient = customer_email(doc)
        if not recipient:
            doc.add_comment(
                "Comment",
                _("No payment email sent: the customer has no email address."),
            )
            return

        subject = get_subject(doc)
        build_payment_request(doc, amount, recipient, send_email=True, subject=subject)
    except Exception:  # noqa: BLE001 - a background send records its failure on the document
        traceback = frappe.get_traceback()
        # ERPNext sends inside the request's submit; an unsent request must not stay behind.
        frappe.db.rollback(save_point=savepoint)
        log_error_for(
            title=f"Paystack payment request email failed: {name}",
            message=traceback,
            reference_doctype=doctype,
            reference_name=name,
        )


def get_subject(doc: Any) -> str:
    """Return the email subject for a document, naming the company and the document."""
    if doc.doctype == SALES_ORDER:
        template = _("Your order from {0} | {1}")
    else:
        template = _("Your invoice from {0} | {1}")
    return template.format(doc.company, doc.name)


def customer_email(doc: Any) -> str | None:
    """Return the contact email on the document, else the customer's own."""
    return doc.get("contact_email") or frappe.db.get_value(
        "Customer", doc.customer, "email_id"
    )
