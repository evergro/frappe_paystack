"""
Invoice emails that carry no payment link: the card notice and the plain invoice.

The pay-link email is a Payment Request (customer_emails.py). These two are sent by us.
"""

from typing import Any

import frappe
from frappe import _
from frappe.utils import add_days, formatdate, getdate, now_datetime

from frappe_paystack.api import get_payable_amount
from frappe_paystack.utils import log_error_for
from frappe_paystack.utils.customer_emails import (
    CARD_NOTICE,
    PLAIN_INVOICE,
    customer_email,
    get_email_kind,
    get_subject,
)
from frappe_paystack.utils.recorded_email import send_recorded_email
from frappe_paystack.utils.subscription import COLLECTION_HOUR, collectable_card

TEMPLATE_FOLDER = "frappe_paystack/templates/emails"
TEMPLATES = {
    CARD_NOTICE: f"{TEMPLATE_FOLDER}/invoice_card_notice.html",
    PLAIN_INVOICE: f"{TEMPLATE_FOLDER}/invoice_plain.html",
}


def get_next_charge_date(doc: Any):
    """Return the date the card is charged: the due date, or the next collection if that has passed."""
    now = now_datetime()
    first_run = getdate(now) if now.hour < COLLECTION_HOUR else add_days(getdate(now), 1)
    return max(getdate(doc.due_date), first_run)


def get_card_description(doc: Any, card: str | None = None) -> str:
    """Return the card in words for the customer, for example 'Visa card ending 4081'. Never the code."""
    card = card or collectable_card(doc)
    brand, last4 = frappe.db.get_value("Paystack Customer Authorization", card, ["brand", "last4"])
    if not last4:
        return _("saved card")
    kind = _("{0} card").format(brand.title()) if brand else _("card")
    return _("{0} ending {1}").format(kind, last4)


def get_context(doc: Any, kind: str) -> dict:
    """Return what the template for this kind of email reads."""
    context = {"doc": doc, "has_pdf": True}
    if kind == CARD_NOTICE:
        context.update(
            {
                "card_description": get_card_description(doc),
                "charge_date": formatdate(get_next_charge_date(doc)),
                "charge_time": f"{COLLECTION_HOUR}:00",
            }
        )
    return context


def render_overdue_notice(doc: Any, card: str, charge_date: Any) -> str:
    """Render the card notice for an overdue invoice or order, charged on the given date."""
    context = {
        "doc": doc,
        "card_description": get_card_description(doc, card),
        "charge_date": formatdate(charge_date),
        "charge_time": f"{COLLECTION_HOUR}:00",
        "payable_amount": get_payable_amount(doc),
        "is_overdue_notice": True,
    }
    return frappe.render_template(TEMPLATES[CARD_NOTICE], context)  # nosemgrep - constant template path


def render_invoice_email(doc: Any, kind: str) -> str:
    """Render the email for a Sales Invoice."""
    return frappe.render_template(
        TEMPLATES[kind], get_context(doc, kind)
    )  # nosemgrep - constant template path


def send_invoice_notice(doctype: str, name: str) -> None:
    """Email the invoice with its PDF to the customer, logging a failure against the invoice."""
    try:
        doc = frappe.get_doc(doctype, name)
        # The job runs after the submit; the invoice may have been paid or switched off since.
        kind = get_email_kind(doc)
        if kind not in TEMPLATES:
            return

        recipient = customer_email(doc)
        if not recipient:
            doc.add_comment("Comment", _("No invoice email sent: the customer has no email address."))
            return

        send_recorded_email(
            recipients=recipient,
            subject=get_subject(doc),
            message=render_invoice_email(doc, kind),
            attachments=[frappe.attach_print(doctype, name, file_name=name)],
            reference_doctype=doctype,
            reference_name=name,
        )
    except Exception:  # noqa: BLE001 - a background send records its failure on the document
        log_error_for(
            title=f"Paystack invoice email failed: {name}",
            message=frappe.get_traceback(),
            reference_doctype=doctype,
            reference_name=name,
        )
