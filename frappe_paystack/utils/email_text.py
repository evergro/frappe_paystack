"""The words every customer email shares: money, dates, greeting, yard or property, terms (spec 013).

Jinja methods, so an email template written in Desk reads the same helpers as the templates in the app. Their
names carry the app prefix because Jinja registers a method by its own name, and every app shares one namespace.
"""

from typing import Any

import frappe
from frappe import _
from frappe.utils import flt, fmt_money, getdate

from frappe_paystack.utils.customer_kind import is_commercial

GATEWAY_DOCTYPE = "Paystack Gateway Setting"
PORTAL_SETTINGS = "Evergro Portal Settings"
COMPANY_NAME = "Evergro Landscapers"


def paystack_money(amount: Any, currency: str = "ZAR") -> str:
    """R1 250,00: rand, a no-break space between thousands and a comma before the cents.

    Another currency keeps the site's own number format."""
    if currency != "ZAR":
        return fmt_money(amount, currency=currency)
    whole, cents = f"{flt(amount):,.2f}".split(".")
    return f"R{whole.replace(',', chr(0xA0))},{cents}"


def paystack_date(day: Any) -> str:
    """Tuesday 5 January, with the year only when it is not this year."""
    day = getdate(day)
    text = f"{day.strftime('%A')} {day.day} {day.strftime('%B')}"
    return text if day.year == getdate().year else f"{text} {day.year}"


def get_first_name(full_name: str | None) -> str:
    words = (full_name or "").split()
    return words[0] if words else _("there")


def is_business(doc: Any) -> bool:
    return is_commercial(doc.get("customer") or doc.get("party"), doc.get("company"))


def paystack_greeting(doc: Any) -> str:
    """Hi Thandi, for a home. A business has no first name of its own, so its contact person's, else Hi there."""
    if not is_business(doc):
        return _("Hi {0},").format(get_first_name(doc.get("customer_name") or doc.get("party_name")))
    contact = doc.get("contact_person")
    first_name = frappe.db.get_value("Contact", contact, "first_name") if contact else None
    return _("Hi {0},").format(first_name or _("there"))


def paystack_place(doc: Any) -> str:
    """The customer's land: a yard at home, a property for a business."""
    return _("property") if is_business(doc) else _("yard")


def paystack_terms(company: str | None) -> frappe._dict:
    """The late fee and notice rules, from the settings, for the words that quote them."""
    settings = (
        frappe.db.get_value(
            GATEWAY_DOCTYPE,
            {"enabled": 1, "company": company},
            ["third_reminder_days", "late_fee_percent", "service_pause_days"],
            as_dict=True,
        )
        if company
        else None
    ) or frappe._dict()
    hours = 0
    if frappe.db.exists("DocType", PORTAL_SETTINGS):
        hours = frappe.db.get_single_value(PORTAL_SETTINGS, "reschedule_cut_off_hours") or 0
    return frappe._dict(
        fee_days=settings.get("third_reminder_days"),
        fee_percent=f"{flt(settings.get('late_fee_percent')):g}",
        pause_days=settings.get("service_pause_days"),
        reschedule_hours=int(hours) or None,
    )


def has_line_discount(doc: Any) -> bool:
    return any(
        flt(item.get("discount_amount")) > 0 or flt(item.get("discount_percentage")) > 0 for item in doc.items
    )


def paystack_is_first_cut(doc: Any) -> bool:
    """Report whether this invoice is a plan's first one and carries the offer's discount on its lines.

    A discount on a later invoice, or only on the whole invoice, is not the free first cut."""
    if doc.doctype != "Sales Invoice" or not doc.get("subscription") or not has_line_discount(doc):
        return False
    earlier = frappe.db.exists(
        "Sales Invoice",
        {
            "subscription": doc.subscription,
            "docstatus": 1,
            "name": ["not in", [doc.name, doc.get("amended_from") or doc.name]],
            "posting_date": ["<=", doc.posting_date],
        },
    )
    return not earlier


def get_subject(doc: Any) -> str:
    """Evergro Landscapers: Invoice IN261214 for your yard. The reference is what the customer quotes back."""
    kind = _("Order") if doc.doctype == "Sales Order" else _("Invoice")
    return _("{0}: {1} {2} for your {3}").format(COMPANY_NAME, kind, doc.name, paystack_place(doc))
