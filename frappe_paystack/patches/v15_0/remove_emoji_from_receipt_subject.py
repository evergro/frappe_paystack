"""Take the emoji out of the receipt Notification's subject (spec 061, Decision 37), unless staff changed it."""

import frappe

RECEIPT_NOTIFICATION = "Payment Received - Thank You"
OLD_SUBJECT = "Payment Received ✅ Thank You | {{ doc.name }}"
NEW_SUBJECT = "Payment Received, Thank You | {{ doc.name }}"


def execute() -> None:
    if (
        frappe.db.get_value("Notification", RECEIPT_NOTIFICATION, "subject")
        == OLD_SUBJECT
    ):
        frappe.db.set_value(
            "Notification", RECEIPT_NOTIFICATION, "subject", NEW_SUBJECT
        )
        frappe.cache.hdel("notifications", "Payment Entry")
