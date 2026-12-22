"""Give the customer emails Evergro's voice (spec 013), leaving every record staff changed.

A record is rewritten only when it still holds a version this app shipped earlier (its hash is in
`shipped_email_versions.json`) or a subject this app shipped earlier. Anything else was edited in Desk and stays.
Safe to run twice: after the first run the record holds the new text, which is not an earlier version.
"""

import hashlib
import json
from pathlib import Path

import frappe

from frappe_paystack.setup import (
    RECEIPT_NOTIFICATION,
    RECEIPT_SUBJECT,
    default_payment_request_message,
)
from frappe_paystack.utils import reminder_notices as notices

HERE = Path(__file__).parent
OLD_RECEIPT_SUBJECTS = (
    "Payment Received ✅ Thank You | {{ doc.name }}",
    "Payment Received, Thank You | {{ doc.name }}",
)
OLD_NOTIFICATION_SUBJECTS = {
    "Payment Reminder 1": "Reminder: invoice {{ doc.overdue_payments[0].sales_invoice }} is overdue | {{ doc.company }}",
    "Payment Reminder 2": (
        "Second reminder: invoice {{ doc.overdue_payments[0].sales_invoice }} is overdue | {{ doc.company }}"
    ),
    "Payment Reminder 3 (Final)": (
        "Final reminder: invoice {{ doc.overdue_payments[0].sales_invoice }} is overdue and a late fee applies"
        " | {{ doc.company }}"
    ),
    "Payment Reminder 3 (Final, Invoice Replaced)": (
        "Final reminder: invoice {{ doc.name }} is overdue and a late fee applies | {{ doc.company }}"
    ),
    "Card Charge Notice (Overdue Invoice)": "Your card will be charged | {{ doc.name }}",
    "Card Charge Notice (Overdue Order)": "Your card will be charged | {{ doc.name }}",
}
OLD_TEMPLATE_SUBJECTS = {
    "Payment Reminder 1 (send by hand)": "Reminder: an invoice is overdue",
    "Payment Reminder 2 (send by hand)": "Second reminder: an invoice is overdue",
    "Payment Reminder 3 Final (send by hand)": "Final reminder: an invoice is overdue and a late fee applies",
    "Card Charge Notice (send by hand)": "Your card will be charged | {{ name }}",
}


def get_hash(text: str | None) -> str:
    return hashlib.sha256((text or "").replace("\r\n", "\n").strip().encode()).hexdigest()


def is_unedited(text: str | None, versions: list[str]) -> bool:
    """Report whether the stored text is empty or a version this app shipped."""
    return not (text or "").strip() or get_hash(text) in versions


def refresh_field(doctype: str, name: str, field: str, new_text: str, versions: list[str]) -> None:
    if not frappe.db.exists(doctype, name):
        return
    stored = frappe.db.get_value(doctype, name, field)
    # A later run, or the other patch that reads these files, finds the new text already there
    if get_hash(stored) == get_hash(new_text):
        return
    if not is_unedited(stored, versions):
        # Edited in Desk: the deploy log names it so staff can copy the new wording by hand
        print(f"refresh_email_wording: kept the edited {field} of {doctype} {name}")
        return
    frappe.db.set_value(doctype, name, field, new_text, update_modified=False)


def refresh_subject(doctype: str, name: str, old_subjects: tuple, new_subject: str) -> None:
    if frappe.db.exists(doctype, name) and frappe.db.get_value(doctype, name, "subject") in old_subjects:
        frappe.db.set_value(doctype, name, "subject", new_subject, update_modified=False)


def refresh_notifications(known: dict) -> None:
    for name, _document_type, _method, subject, body in notices.NOTIFICATIONS:
        refresh_field("Notification", name, "message", notices.read_template(body), known[body])
        refresh_subject("Notification", name, (OLD_NOTIFICATION_SUBJECTS[name],), subject)
    refresh_field(
        "Notification",
        RECEIPT_NOTIFICATION,
        "message",
        frappe.read_file(
            frappe.get_app_path("frappe_paystack", "templates", "emails", "payment_received.html")
        ),
        known["payment_received"],
    )
    refresh_subject("Notification", RECEIPT_NOTIFICATION, OLD_RECEIPT_SUBJECTS, RECEIPT_SUBJECT)
    frappe.cache.hdel("notifications", "Payment Entry")


def refresh_email_templates(known: dict) -> None:
    for name, subject, body in notices.TEMPLATES:
        refresh_field("Email Template", name, "response_html", notices.read_template(body), known[body])
        refresh_subject("Email Template", name, (OLD_TEMPLATE_SUBJECTS[name],), subject)


def refresh_payment_request_message(known: dict) -> None:
    for account in frappe.get_all(
        "Payment Gateway Account", filters={"payment_gateway": "Paystack"}, pluck="name", order_by="name"
    ):
        refresh_field(
            "Payment Gateway Account",
            account,
            "message",
            default_payment_request_message(),
            known["payment_request_message"],
        )


def execute() -> None:
    known = json.loads((HERE / "shipped_email_versions.json").read_text())
    refresh_notifications(known)
    refresh_email_templates(known)
    refresh_payment_request_message(known)
