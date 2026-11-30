"""
Customer emails rendered from the Email Templates staff edit in Desk.

A template sees every field of its document at the top level, the way the Desk
email dialog renders one, plus `doc` and the extras each email adds.
"""

from typing import Any

import frappe
from frappe import _
from frappe.core.doctype.communication.email import make as make_communication
from frappe.utils import fmt_money

from frappe_paystack.api import get_payable_amount
from frappe_paystack.utils import log_error_for
from frappe_paystack.utils.payment_request import (
    open_payment_request,
    payment_request_checkout_url,
)

GATEWAY_DOCTYPE = "Paystack Gateway Setting"
SALES_INVOICE = "Sales Invoice"
SALES_ORDER = "Sales Order"

# The Paystack Gateway Setting field naming each document's template.
TEMPLATE_FIELDS = {
    SALES_INVOICE: "sales_invoice_email_template",
    SALES_ORDER: "sales_order_email_template",
}


def email_template_for(doc: Any) -> str | None:
    """Return the Email Template the company's enabled gateway names for this doctype."""
    if not doc.get("company"):
        return None
    return frappe.db.get_value(
        GATEWAY_DOCTYPE,
        {"enabled": 1, "company": doc.company},
        TEMPLATE_FIELDS[doc.doctype],
    )


def is_collected_by_saved_card(invoice: Any) -> bool:
    """Report whether the subscription job will charge this invoice to a saved card."""
    from frappe_paystack.utils.subscription import (
        auto_charge_companies,
        collectable_card,
    )

    if (
        invoice.doctype != SALES_INVOICE
        or not invoice.get("subscription")
        or invoice.company not in auto_charge_companies()
    ):
        return False
    return bool(collectable_card(invoice))


def is_payment_request_email_due(doc: Any) -> bool:
    """Report whether this submitted invoice or order should email the customer a Paystack link."""
    if doc.get("is_return") or get_payable_amount(doc) <= 0:
        return False
    if not email_template_for(doc):
        return False
    return not is_collected_by_saved_card(doc)


def queue_payment_request_email(doc: Any, method: str | None = None) -> None:
    """Send the payment request email once the submit commits, so a mail error never blocks it."""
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
    """Email the document and a Paystack link, logging a failure against the document."""
    try:
        doc = frappe.get_doc(doctype, name)
        recipient = customer_email(doc)
        if not recipient:
            doc.add_comment(
                "Comment",
                _("No payment email sent: the customer has no email address."),
            )
            return

        amount = get_payable_amount(doc)
        payment_url = payment_request_checkout_url(doc, amount, recipient)
        extras = {
            "payment_url": payment_url,
            "amount": fmt_money(amount, currency=doc.currency),
            "payment_request": open_payment_request(doc, amount),
        }
        send_template_email(doc, email_template_for(doc), recipient, extras)
    except Exception:  # noqa: BLE001 - a background send records its failure on the document
        log_error_for(
            title=f"Paystack payment request email failed: {name}",
            message=frappe.get_traceback(),
            reference_doctype=doctype,
            reference_name=name,
        )


def customer_email(doc: Any) -> str | None:
    """Return the contact email on the document, else the customer's own."""
    return doc.get("contact_email") or frappe.db.get_value(
        "Customer", doc.customer, "email_id"
    )


def template_context(doc: Any, extras: dict) -> dict:
    """Return the variables a template sees: every document field, `doc` and the extras."""
    context = doc.as_dict()
    context.update(extras)
    context["doc"] = doc
    return context


def send_template_email(
    doc: Any, template_name: str, recipient: str, extras: dict
) -> None:
    """Render an Email Template for the document and send it with the document's PDF."""
    template = frappe.get_doc("Email Template", template_name)
    email = template.get_formatted_email(template_context(doc, extras))
    make_communication(
        doctype=doc.doctype,
        name=doc.name,
        subject=email["subject"],
        content=email["message"],
        recipients=[recipient],
        send_email=True,
        print_format=frappe.get_meta(doc.doctype).default_print_format or "Standard",
        email_template=template_name,
    )
