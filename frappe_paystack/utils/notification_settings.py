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


def set_receipt_recipient(doc, method: str | None = None) -> None:
    """Set who the receipt Notification emails on a Payment Entry of a customer.

    The condition sees only the document, so a customer who turned invoice emails off gets a blank
    recipient. A received payment without a contact email takes the Customer's."""
    if doc.get("party_type") != "Customer":
        return
    if not is_email_allowed(doc.get("party"), INVOICES):
        doc.contact_email = None
    elif doc.get("payment_type") == "Receive" and not doc.get("contact_email"):
        doc.contact_email = frappe.db.get_value("Customer", doc.party, "email_id")
