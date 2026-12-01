"""
Mark customers whose service is paused for non-payment (spec 008).

The mark is the standard Customer tag "Service Paused", which staff see and filter on in the
Customer list. No crew app exists yet: it reads `is_service_paused` when it does.
"""

import frappe
from frappe import _
from frappe.desk.doctype.tag.tag import add_tag, remove_tag
from frappe.utils import add_days, nowdate

from frappe_paystack.utils.payment_reminders import (
    get_reminder_companies,
    get_reminder_settings,
)
from frappe_paystack.utils.subscription import COLLECTABLE_STATUSES, SALES_INVOICE

CUSTOMER = "Customer"
SERVICE_PAUSED_TAG = "Service Paused"


def is_service_paused(customer: str) -> bool:
    """Report whether the customer's service is paused for non-payment."""
    return bool(
        frappe.db.exists(
            "Tag Link",
            {
                "document_type": CUSTOMER,
                "document_name": customer,
                "tag": SERVICE_PAUSED_TAG,
            },
        )
    )


def get_paused_customers() -> set[str]:
    """Return every customer carrying the Service Paused tag."""
    return set(
        frappe.get_all(
            "Tag Link",
            filters={"document_type": CUSTOMER, "tag": SERVICE_PAUSED_TAG},
            pluck="document_name",
        )
    )


def get_overdue_customers(company: str, days: int) -> set[str]:
    """Return the customers with an unpaid invoice overdue by at least this many days."""
    return set(
        frappe.get_all(
            SALES_INVOICE,
            filters={
                "company": company,
                "docstatus": 1,
                "is_return": 0,
                "status": ["in", list(COLLECTABLE_STATUSES)],
                "outstanding_amount": [">", 0],
                "due_date": ["<=", add_days(nowdate(), -days)],
            },
            pluck="customer",
        )
    )


def get_customers_to_pause() -> set[str] | None:
    """Return who should be paused today, or None when no company pauses service."""
    pausing = [
        (company, settings.service_pause_days)
        for company in get_reminder_companies()
        if (settings := get_reminder_settings(company)).service_pause_days > 0
    ]
    if not pausing:
        return None
    return set().union(
        *(get_overdue_customers(company, days) for company, days in pausing)
    )


def set_pause(customer: str, is_paused: bool) -> None:
    """Add or remove the tag and say why on the Customer."""
    if is_paused:
        add_tag(SERVICE_PAUSED_TAG, CUSTOMER, customer)
        message = _(
            "Service paused: an invoice is overdue by the pause days. It resumes when the invoices are paid."
        )
    else:
        remove_tag(SERVICE_PAUSED_TAG, CUSTOMER, customer)
        message = _(
            "Service resumed: no invoice is overdue by the pause days any more."
        )
    frappe.get_doc(CUSTOMER, customer).add_comment("Comment", message)


def update_service_pauses() -> None:
    """Pause the customers who are overdue enough and resume those who are not. Safe to run twice."""
    should_pause = get_customers_to_pause()
    if should_pause is None:
        return

    paused = get_paused_customers()
    for customer in sorted(should_pause - paused):
        set_pause(customer, True)
    for customer in sorted(paused - should_pause):
        set_pause(customer, False)
