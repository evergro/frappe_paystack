"""Create the payment receipt Notification, switched off, on an existing site."""

from frappe_paystack.setup import ensure_receipt_notification


def execute() -> None:
    ensure_receipt_notification()
