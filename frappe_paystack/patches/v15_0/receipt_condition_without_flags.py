"""Replace the receipt condition's document flag, which Frappe 15.130 refuses, with a read of the customer's setting."""

from frappe_paystack.setup import ensure_receipt_obeys_notification_settings


def execute() -> None:
    ensure_receipt_obeys_notification_settings()
