"""Make the receipt Notification skip customers who turned invoice emails off."""

from frappe_paystack.setup import ensure_receipt_obeys_notification_settings


def execute() -> None:
    ensure_receipt_obeys_notification_settings()
