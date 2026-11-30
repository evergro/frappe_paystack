"""Show the Default Payment Request Message as an HTML code editor."""

from frappe_paystack.setup import ensure_message_is_code_editor


def execute() -> None:
    ensure_message_is_code_editor()
