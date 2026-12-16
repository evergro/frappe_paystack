"""Ask the portal whether a customer wants a kind of message, when the portal is installed."""

import frappe

PORTAL_APP = "portal"
PORTAL_HELPER = "portal.services.notifications.is_message_allowed"
EMAIL = "Email"
INVOICES = "invoices"


def is_email_allowed(customer: str | None, kind: str) -> bool:
    """
    Report whether the customer wants this kind of email.

    Without the portal there is no customer choice, so every email is allowed. The helper
    is looked up by name, so this app never imports the portal.
    """
    if not customer or PORTAL_APP not in frappe.get_installed_apps():
        return True

    return bool(frappe.get_attr(PORTAL_HELPER)(customer, EMAIL, kind))


def clear_receipt_email_for_opt_out(doc, method: str | None = None) -> None:
    """Blank the receipt recipient of a Payment Entry whose customer turned invoice emails off.

    The receipt Notification's condition sees only the document, so the opt-out is the missing recipient.
    """
    if doc.get("party_type") == "Customer" and not is_email_allowed(doc.get("party"), INVOICES):
        doc.contact_email = None
