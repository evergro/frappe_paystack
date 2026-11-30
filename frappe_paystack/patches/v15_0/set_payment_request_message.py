"""Give each Paystack Payment Gateway Account the default payment request email."""

from frappe_paystack.setup import (
    ensure_message_fields_keep_jinja,
    ensure_payment_request_message,
)


def execute() -> None:
    ensure_message_fields_keep_jinja()
    ensure_payment_request_message()
