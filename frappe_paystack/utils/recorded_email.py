"""
Sending an email so it is recorded as a Communication on its document.

frappe.sendmail only queues the email. Staff emails and Notifications go through a
Communication, which is what the document's timeline shows and what later code can look
up. Every email we send to a customer takes the same route.
"""

from typing import Any

import frappe
from frappe.core.doctype.communication.email import _make
from frappe.email.doctype.email_account.email_account import EmailAccount


def get_company_sender() -> str:
    """Return the default outgoing address, so a job running as Administrator still sends from the company."""
    account = EmailAccount.find_default_outgoing()
    if not account:
        frappe.throw(
            frappe._("Set a default outgoing Email Account to send emails."),
            frappe.OutgoingEmailError,
        )
    return account.default_sender


def send_recorded_email(
    recipients: str | list[str],
    subject: str,
    message: str,
    reference_doctype: str,
    reference_name: str,
    attachments: list[Any] | None = None,
    now: bool = False,
) -> str:
    """Send the email through a Communication on the document and return the Communication's name."""
    result = _make(
        doctype=reference_doctype,
        name=reference_name,
        content=message,
        subject=subject,
        sender=get_company_sender(),
        recipients=recipients,
        send_email=True,
        attachments=attachments,
        now=now,
        # The templates carry their own sign-off.
        add_signature=False,
    )
    return result["name"]
