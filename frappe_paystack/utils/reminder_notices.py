"""
The overdue reminders as standard records, so staff change the words in Desk (spec 011).

Each reminder is a Notification on the event Method: the job calls the method on the Dunning or the
invoice and Frappe emails it. A matching Email Template lets staff send the same words by hand from the
document's Email dialog. The app only creates a record that is missing and never writes over one.
"""

from typing import Any

import frappe
from frappe.utils import add_days, date_diff, flt, nowdate

from frappe_paystack.api import get_payable_amount, make_payment_link
from frappe_paystack.utils.customer_kind import is_commercial
from frappe_paystack.utils.email_text import paystack_date
from frappe_paystack.utils.printing import paystack_payment_link
from frappe_paystack.utils.subscription import COLLECTION_HOUR, GATEWAY_DOCTYPE, SALES_INVOICE

DUNNING = "Dunning"
SALES_ORDER = "Sales Order"
REMINDER_METHODS = {
    1: "paystack_first_reminder",
    2: "paystack_second_reminder",
    3: "paystack_final_reminder",
}
CARD_NOTICE_METHOD = "paystack_overdue_card_notice"
FOLDER = "templates/reminders"

DUNNING_INVOICE = "{{ doc.overdue_payments[0].sales_invoice }}"
# Every subject names the company and the invoice, which is what the customer quotes back to us
SUBJECT_1 = "Evergro Landscapers: Invoice " + DUNNING_INVOICE + " is overdue"
SUBJECT_2 = "Evergro Landscapers: Invoice " + DUNNING_INVOICE + " is still unpaid"
SUBJECT_3 = "Evergro Landscapers: Late fee added to invoice " + DUNNING_INVOICE
SUBJECT_REPLACED = "Evergro Landscapers: Invoice {{ doc.name }} replaces {{ doc.amended_from }}, with a late fee"
SUBJECT_CARD = "Evergro Landscapers: We will charge your card for {{ doc.name }}"

# name, document type, method, subject, body file
NOTIFICATIONS = (
    ("Payment Reminder 1", DUNNING, REMINDER_METHODS[1], SUBJECT_1, "reminder_1"),
    ("Payment Reminder 2", DUNNING, REMINDER_METHODS[2], SUBJECT_2, "reminder_2"),
    ("Payment Reminder 3 (Final)", DUNNING, REMINDER_METHODS[3], SUBJECT_3, "reminder_final"),
    (
        "Payment Reminder 3 (Final, Invoice Replaced)",
        SALES_INVOICE,
        REMINDER_METHODS[3],
        SUBJECT_REPLACED,
        "reminder_final",
    ),
    ("Card Charge Notice (Overdue Invoice)", SALES_INVOICE, CARD_NOTICE_METHOD, SUBJECT_CARD, "card_notice"),
    ("Card Charge Notice (Overdue Order)", SALES_ORDER, CARD_NOTICE_METHOD, SUBJECT_CARD, "card_notice"),
)
# Email Templates render with the document's fields, so the subjects name those
TEMPLATES = (
    ("Payment Reminder 1 (send by hand)", "Evergro Landscapers: Invoice {{ name }} is overdue", "staff_reminder_1"),
    ("Payment Reminder 2 (send by hand)", "Evergro Landscapers: Invoice {{ name }} is still unpaid", "staff_reminder_2"),
    (
        "Payment Reminder 3 Final (send by hand)",
        "Evergro Landscapers: Late fee added to invoice {{ name }}",
        "staff_reminder_final",
    ),
    ("Card Charge Notice (send by hand)", "Evergro Landscapers: We will charge your card for {{ name }}", "staff_card_notice"),
)


def read_template(name: str) -> str:
    return frappe.read_file(frappe.get_app_path("frappe_paystack", FOLDER, f"{name}.html"))


def get_reminder_invoice(doc: Any) -> Any:
    if doc.doctype == SALES_INVOICE:
        return doc
    name = next(row.sales_invoice for row in doc.overdue_payments if row.sales_invoice)
    return frappe.get_doc(SALES_INVOICE, name)


def get_reminder_days(company: str) -> Any:
    return frappe.db.get_value(
        GATEWAY_DOCTYPE,
        {"enabled": 1, "company": company},
        ["third_reminder_days", "late_fee_percent", "service_pause_days"],
        as_dict=True,
    ) or frappe._dict()


def open_pay_link(invoice: Any, target: Any) -> None:
    """Make the checkout link before the Notification renders: a template may not read the gateway's keys."""
    if not is_commercial(invoice.customer, invoice.company) and get_payable_amount(target) > 0:
        make_payment_link(target)


def set_recipient(doc: Any, recipient: str) -> None:
    """The Notification emails the document's contact, and reads the document again, so it is saved."""
    if doc.contact_email != recipient:
        doc.db_set("contact_email", recipient, update_modified=False)


def paystack_reminder(doctype: str, name: str) -> dict:
    """What a reminder says about an overdue invoice, from its Dunning or from the invoice itself."""
    from frappe_paystack.utils.late_fee_amendment import get_late_fee_amount

    doc = frappe.get_doc(doctype, name)
    doc.check_permission("read")
    invoice = get_reminder_invoice(doc)
    settings = get_reminder_days(invoice.company)
    is_dunning = doctype == DUNNING
    return frappe._dict(
        invoice=invoice,
        overdue_days=date_diff(nowdate(), invoice.due_date),
        fee=flt(doc.dunning_fee) if is_dunning else get_late_fee_amount(invoice),
        fee_percent=f"{flt(settings.late_fee_percent):g}",
        fee_days=settings.third_reminder_days,
        pause_days=settings.service_pause_days,
        payable_amount=flt(doc.grand_total) if is_dunning else flt(invoice.outstanding_amount),
        pay_url=paystack_payment_link(doc) or None,
        replaces=None if is_dunning else invoice.amended_from,
    )


def paystack_card_notice(doctype: str, name: str) -> dict:
    """What the notice before an overdue card charge says. The job charges on the next day's run."""
    from frappe_paystack.utils.invoice_emails import get_card_description
    from frappe_paystack.utils.overdue_collection import get_overdue_card

    doc = frappe.get_doc(doctype, name)
    doc.check_permission("read")
    card = get_overdue_card(doc)
    return frappe._dict(
        document=doc,
        card=get_card_description(doc, card) if card else frappe._("saved card"),
        charge_date=paystack_date(add_days(nowdate(), 1)),
        charge_time=f"{COLLECTION_HOUR}:00",
        payable_amount=get_payable_amount(doc),
    )


def ensure_notifications() -> None:
    for name, document_type, method, subject, body in NOTIFICATIONS:
        if frappe.db.exists("Notification", name) or not frappe.db.exists("DocType", document_type):
            continue
        frappe.get_doc(
            {
                "doctype": "Notification",
                "name": name,
                "enabled": 1,
                "channel": "Email",
                "document_type": document_type,
                "event": "Method",
                "method": method,
                "subject": subject,
                "message_type": "HTML",
                "message": read_template(body),
                "recipients": [{"receiver_by_document_field": "contact_email"}],
            }
        ).insert(ignore_permissions=True, set_name=name)


def ensure_email_templates() -> None:
    for name, subject, body in TEMPLATES:
        if frappe.db.exists("Email Template", name):
            continue
        frappe.get_doc(
            {
                "doctype": "Email Template",
                "name": name,
                "subject": subject,
                "use_html": 1,
                "response_html": read_template(body),
            }
        ).insert(ignore_permissions=True, set_name=name)


def ensure_reminder_records() -> None:
    """Safe to run twice: only a missing record is made."""
    ensure_notifications()
    ensure_email_templates()
