"""Make the stored receipt and payment request emails fit a phone, leaving every record staff changed.

The reminders need nothing: their records extend the layout file. Safe to run twice.
"""

import json

import frappe

from frappe_paystack.patches.v15_0.refresh_email_wording import (
    HERE,
    refresh_field,
    refresh_payment_request_message,
)
from frappe_paystack.setup import RECEIPT_NOTIFICATION


def execute() -> None:
    known = json.loads((HERE / "shipped_email_versions.json").read_text())
    path = frappe.get_app_path("frappe_paystack", "templates", "emails", "payment_received.html")
    refresh_field(
        "Notification", RECEIPT_NOTIFICATION, "message", frappe.read_file(path), known["payment_received"]
    )
    frappe.cache.hdel("notifications", "Payment Entry")
    refresh_payment_request_message(known)
