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
from frappe_paystack.utils.payment_request import (
    build_payment_request,
    open_payment_request,
)

GATEWAY_DOCTYPE = "Paystack Gateway Setting"
SALES_INVOICE = "Sales Invoice"
SALES_ORDER = "Sales Order"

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


def is_payment_request_email_due(doc: Any) -> bool:
    """Report whether this submitted invoice or order should email the customer a Paystack link."""
    if doc.get("is_return") or get_payable_amount(doc) <= 0:
        return False
    if not is_switched_on(doc):
        return False
    return not is_collected_by_saved_card(doc)


def queue_payment_request_email(doc: Any, method: str | None = None) -> None:
    """Make the payment request once the submit commits, so a mail error never blocks it."""
    if not is_payment_request_email_due(doc):
        return

    frappe.enqueue(
        "frappe_paystack.utils.customer_emails.send_payment_request_email",
        queue="short",
        job_id=f"paystack_payment_request_email::{doc.doctype}::{doc.name}",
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

        subject = (
            _("Your order from {0} | {1}")
            if doctype == SALES_ORDER
            else _("Your invoice from {0} | {1}")
        ).format(doc.company, doc.name)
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


def customer_email(doc: Any) -> str | None:
    """Return the contact email on the document, else the customer's own."""
    return doc.get("contact_email") or frappe.db.get_value(
        "Customer", doc.customer, "email_id"
    )
