"""Create the default customer Email Templates on an existing site."""

from frappe_paystack.setup import ensure_email_templates


def execute() -> None:
    ensure_email_templates()
