"""
The details a logged-in customer fixes on the checkout page: the email and
mobile on their primary Contact, and their billing Address.

The caller checks the session user owns the customer first.
"""

import re
from typing import Any, Optional

import frappe
from frappe import _
from frappe.utils import validate_email_address

BILLING_ADDRESS_TYPE = "Billing"


class InvalidPayerDetails(frappe.ValidationError):
    pass


def billing_address_name(customer: str) -> Optional[str]:
    """Return the customer's newest enabled billing address."""
    linked = frappe.get_all(
        "Dynamic Link",
        filters={"parenttype": "Address", "link_doctype": "Customer", "link_name": customer},
        pluck="parent",
    )
    if not linked:
        return None

    return frappe.db.get_value(
        "Address",
        {"name": ["in", linked], "disabled": 0, "address_type": BILLING_ADDRESS_TYPE},
        "name",
        order_by="modified desc",
    )


def billing_address_parts(customer: str) -> dict:
    """Return the billing address as the edit form fills it."""
    name = billing_address_name(customer)
    values = frappe.db.get_value("Address", name, ["address_line1", "city", "pincode"], as_dict=True) if name else None
    return {key: (values or {}).get(key) or "" for key in ("address_line1", "city", "pincode")}


def save_payer_details(customer: str, email: str, mobile: str, address_line1: str, city: str, pincode: str) -> None:
    """Check the details, then save them to the primary Contact and the billing Address."""
    email = validate_email_address((email or "").strip())
    if not email:
        frappe.throw(_("Enter a valid email address."), InvalidPayerDetails)

    address = {"address_line1": (address_line1 or "").strip(), "city": (city or "").strip(), "pincode": (pincode or "").strip()}
    if not address["address_line1"] or not address["city"]:
        frappe.throw(_("Enter your street address and city."), InvalidPayerDetails)

    save_primary_contact(customer, email, (mobile or "").strip())
    save_billing_address(customer, address)


def primary_contact(customer: str) -> Any:
    """Return the customer's primary Contact, or a new one linked to the customer."""
    name = frappe.db.get_value("Customer", customer, "customer_primary_contact")
    if name:
        return frappe.get_doc("Contact", name)

    contact = frappe.new_doc("Contact")
    contact.first_name = frappe.db.get_value("Customer", customer, "customer_name")
    contact.is_primary_contact = 1
    contact.append("links", {"link_doctype": "Customer", "link_name": customer})
    return contact


def is_same_detail(stored: Optional[str], typed: str) -> bool:
    """A number is one number as 0821234567 and as +27821234567: another app may store it in the long form."""
    if stored == typed or "@" in typed:
        return stored == typed
    stored_digits, typed_digits = (re.sub(r"\D", "", value or "") for value in (stored, typed))
    return len(typed_digits) >= 9 and stored_digits[-9:] == typed_digits[-9:]


def make_primary_row(contact: Any, table: str, field: str, value: str, flag: str) -> None:
    """Mark the row holding value primary, adding it when the contact does not have it yet."""
    for row in contact.get(table):
        row.set(flag, 0)

    row = next((row for row in contact.get(table) if is_same_detail(row.get(field), value)), None)
    if not row:
        row = contact.append(table, {field: value})
    row.set(flag, 1)


def save_primary_contact(customer: str, email: str, mobile: str) -> None:
    contact = primary_contact(customer)
    make_primary_row(contact, "email_ids", "email_id", email, "is_primary")
    if mobile:
        make_primary_row(contact, "phone_nos", "phone", mobile, "is_primary_mobile_no")
    contact.save(ignore_permissions=True)

    # As ERPNext's Customer.create_primary_contact does: the Customer keeps a copy for lists and documents.
    frappe.db.set_value(
        "Customer",
        customer,
        {"customer_primary_contact": contact.name, "email_id": email, "mobile_no": contact.mobile_no},
    )


def save_billing_address(customer: str, values: dict) -> None:
    """
    Update the billing address in place, or add one.

    One that is also the preferred shipping (service) address is left alone,
    so fixing where invoices go never moves the garden.
    """
    name = billing_address_name(customer)
    if name and not frappe.db.get_value("Address", name, "is_shipping_address"):
        address = frappe.get_doc("Address", name)
    else:
        address = frappe.new_doc("Address")
        address.address_title = frappe.db.get_value("Customer", customer, "customer_name")
        address.address_type = BILLING_ADDRESS_TYPE
        address.country = frappe.defaults.get_global_default("country")
        address.append("links", {"link_doctype": "Customer", "link_name": customer})

    address.update(values)
    address.save(ignore_permissions=True)
