"""What the public checkout page shows about the customer, without the backend ids."""

from typing import Any, Optional

import frappe
from frappe import _
import html
from frappe.utils import flt, fmt_money, formatdate, getdate

# ERPNext has no "service" Address type; this is the one a service address is filed under.
BILLING_ADDRESS_TYPE = "Billing"
SERVICE_ADDRESS_TYPE = "Shipping"
AUTHORISE_AMOUNT = 1.0
DOCUMENT_LABELS = {
    "Sales Invoice": "Invoice",
    "Sales Order": "Order",
    "Dunning": "Payment reminder",
    "POS Invoice": "Receipt",
}


def customer_name(customer: Optional[str]) -> str:
    """Return the name a customer is known by, never their id."""
    if not customer:
        return ""
    return frappe.db.get_value("Customer", customer, "customer_name") or ""


def address_text(customer, address_type=None, preferred_shipping=False):
    """Newest enabled address of a type, or (preferred_shipping) one marked as the preferred shipping address."""
    if not customer:
        return ""
    names = frappe.get_all("Dynamic Link", filters={"parenttype": "Address", "link_doctype": "Customer", "link_name": customer}, pluck="parent")
    if not names:
        return ""
    filters = {"name": ["in", names], "disabled": 0}
    if address_type:
        filters["address_type"] = address_type
    if preferred_shipping:
        filters["is_shipping_address"] = 1
    fields = ["address_line1", "address_line2", "city", "pincode"]
    rows = frappe.get_all("Address", filters=filters, fields=fields, order_by="modified desc", limit_page_length=1)
    if not rows:
        return ""
    # address_line2 holds the suburb.
    return ", ".join(rows[0][field] for field in fields if rows[0][field])

def service_address(customer):
    """A Shipping-type address first; else the billing address marked as the preferred shipping address."""
    return address_text(customer, SERVICE_ADDRESS_TYPE) or address_text(customer, preferred_shipping=True)
 
def is_subscription(order: Any) -> bool:
    """Report whether the document is an invoice an ERPNext Subscription raised."""
    return bool(order.get("subscription"))


def order_lines(order):
    lines = []
    recurring = subscription_view(order).get("recurring_items") or []
    for row in order.get("items") or []:
        # Only the item name: a full description makes the checkout too long to read on a phone.
        name = html.unescape(row.item_name or row.item_code)
        lines.append({"name": name, "description": "", "bullets": [],
                      "qty": flt(row.qty), "amount": flt(row.amount), "recurring": 1 if row.get("item_code") in recurring else 0, "amount_text": fmt_money(flt(row.amount), currency=order.currency)})
    return lines

def document_label(order: Any) -> str:
    """Return the document's number and date, e.g. INV-1048 · 20 June 2025."""
    posted = order.get("posting_date") or order.get("transaction_date")
    # A card check bills no document, so it has no number to show.
    if order.doctype == "Customer":
        return formatdate(getdate(posted), "d MMMM yyyy")
    return f"{order.name} · {formatdate(getdate(posted), 'd MMMM yyyy')}" if posted else order.name

def authorise_view(order):
    """R1 today, the rest on the service day (the invoice due date), then monthly on the 25th. Summer Special invoices only."""
    if not (order.get("campaign") and is_subscription(order)):
        return {}
    outstanding, total = flt(order.get("outstanding_amount")), flt(order.get("grand_total"))
    if outstanding <= AUTHORISE_AMOUNT + 0.01 or abs(outstanding - total) > 0.01:
        return {}
    cur = order.currency
    plan = frappe.db.get_value("Subscription Plan Detail", {"parent": order.subscription}, "plan")
    monthly = fmt_money(flt(frappe.db.get_value("Subscription Plan", plan, "cost")), currency=cur) if plan else ""
    today, later = fmt_money(AUTHORISE_AMOUNT, currency=cur), fmt_money(flt(outstanding - AUTHORISE_AMOUNT, 2), currency=cur)
    when = formatdate(getdate(order.due_date), "EEEE d MMMM")
    company = frappe.db.get_value("Company", order.company, "company_name") or order.company
    return {"authorise": 1, "badge": frappe.db.get_value("Campaign", order.campaign, "campaign_name") or "Summer Special",
            "today_text": today, "later_text": later, "later_date_text": when, "monthly_text": monthly,
            "consent_text": (f"You agree that {company} will charge your card {today} today, {later} on {when} (the date is a preference and will be confirmed), "
                             f"then {monthly} a month on the 25th until you cancel. Cancelling needs 1 month's notice, by WhatsApp, email or call.")}

def is_payer_owner(customer: Optional[str]) -> bool:
    """Report whether the logged-in user is a contact of the customer, ERPNext's portal link."""
    if not customer or frappe.session.user == "Guest":
        return False

    from erpnext.controllers.website_list_for_contact import get_parents_for_user

    return customer in get_parents_for_user("Customer")


def saved_card_view(card: Any) -> dict:
    """A saved card as the checkout lists it. Never the authorization code."""
    month, year = str(card.exp_month or ""), str(card.exp_year or "")
    return {
        "name": card.name,
        "brand": str(card.brand or card.card_type or "Card").strip().title(),
        "last4": card.last4 or "",
        "expiry": f"{month.zfill(2)}/{year[-2:]}" if month and year else "",
    }


def owner_view(company: str, order: Any) -> dict:
    """What only the logged-in customer sees: their saved cards and their login email. A guest gets nothing."""
    from frappe_paystack.frappe_paystack.doctype.paystack_customer_authorization.paystack_customer_authorization import (
        usable_authorizations,
    )

    customer = order.get("customer")
    if not is_payer_owner(customer):
        return {"is_owner": 0, "saved_cards": []}

    # A card check is for a new card: offering the saved one would prove nothing.
    is_card_check = order.doctype == "Customer"

    from frappe_paystack.utils.payer_details import billing_address_parts

    return {
        "is_owner": 1,
        "owner_email": frappe.db.get_value("User", frappe.session.user, "email") or "",
        "billing_address_parts": billing_address_parts(customer),
        "saved_cards": [] if is_card_check else [saved_card_view(card) for card in usable_authorizations(customer, company)],
    }


def period_text(plan: str) -> str:
    """How often a plan bills: "a month", or "every 3 months", "a year" and so on."""
    interval, count = frappe.db.get_value("Subscription Plan", plan, ["billing_interval", "billing_interval_count"])
    unit = (interval or "Month").lower()
    count = int(count or 1)
    return _("a {0}").format(unit) if count == 1 else _("every {0} {1}s").format(count, unit)


def plan_rate(subscription: Any, row: Any) -> float:
    """
    ERPNext's rate for one plan row this period.

    get_plan_rate checks that the session user may read the plan. A customer
    paying by emailed link is a guest, and holding the link is what lets them
    see this checkout, so the rate is read as Administrator.
    """
    from erpnext.accounts.doctype.subscription_plan.subscription_plan import get_plan_rate

    session_user = frappe.session.user
    try:
        frappe.set_user("Administrator")  # nosemgrep - pricing a plan the link holder may not read
        return get_plan_rate(
            row.plan,
            row.qty,
            subscription.party,
            subscription.current_invoice_start,
            subscription.current_invoice_end,
        )
    finally:
        frappe.set_user(session_user)  # nosemgrep - restores the link holder


def recurring_amount(subscription: Any) -> float:
    """
    What each later invoice of the subscription comes to.

    Priced the way ERPNext prices the next invoice: each plan's rate for the
    current period times its quantity, less the subscription's own discount.
    """
    total = sum(flt(plan_rate(subscription, row)) * flt(row.qty) for row in subscription.plans)
    total -= total * flt(subscription.additional_discount_percentage) / 100
    total -= flt(subscription.additional_discount_amount)
    return max(0.0, flt(total, 2))


def subscription_view(order: Any) -> dict:
    """
    For an invoice a Subscription raised: what is due today and what comes every month.

    Staff can add once-off work (a cleanup) to the first invoice, so the
    invoice total is not the monthly amount.
    """
    if not is_subscription(order) or not frappe.db.exists("Subscription", order.subscription):
        return {}

    subscription = frappe.get_doc("Subscription", order.subscription)
    monthly = fmt_money(recurring_amount(subscription), currency=order.currency)
    period = period_text(subscription.plans[0].plan) if subscription.plans else _("a month")
    today = fmt_money(flt(order.get("outstanding_amount")) or flt(order.get("grand_total")), currency=order.currency)
    company = frappe.db.get_value("Company", order.company, "company_name") or order.company
    return {
        "monthly_text": monthly,
        "period_text": period,
        "recurring_items": sorted({frappe.db.get_value("Subscription Plan", row.plan, "item") for row in subscription.plans}),
        "consent_text": _(
            "You agree that {0} will charge your card {1} now, then {2} {3} until you cancel. "
            "You can cancel at any time via WhatsApp, email or call."
        ).format(company, today, monthly, period)
        + " "
        + overdue_consent_text(company),
    }


def overdue_consent_text(company_name: str) -> str:
    """The sentence every consent carries, so what the customer ticked matches what is charged."""
    return _(
        "You also agree that {0} may charge this card for any invoice or order that becomes overdue, "
        "until you remove the card or cancel."
    ).format(company_name)


def card_consent_text(company_name: str) -> str:
    """The wording beside the box for a card check or a card saved on a one-off payment."""
    return _(
        "I authorise {0} to charge this card automatically for my subscription invoices on their "
        "due date, and for any invoice or order that becomes overdue, until I remove the card or cancel."
    ).format(company_name)


def checkout_view(company: str, order: Any) -> dict:
    """Return the customer-facing details the checkout page adds to the amounts."""
    customer = order.get("customer")
    company_name = frappe.db.get_value("Company", company, "company_name") or company
    return {
        "company_name": company_name,
        "consent_text": card_consent_text(company_name),
        "customer_name": customer_name(customer),
        "mobile": (frappe.db.get_value("Customer", customer, "mobile_no") if customer else "") or "",
        "variant": "subscription" if is_subscription(order) else "one_off",
        "card_check": 1 if order.doctype == "Customer" else 0,
        "description": DOCUMENT_LABELS.get(order.doctype, order.doctype),
        "document_label": document_label(order),
        "lines": order_lines(order),
        "subtotal": flt(order.get("total")),
        "subtotal_text": fmt_money(flt(order.get("total")), currency=order.currency),
        "discount": flt(order.get("discount_amount")),
        "discount_text": fmt_money(flt(order.get("discount_amount")), currency=order.currency),
        "taxes": flt(order.get("total_taxes_and_charges")),
        "taxes_text": fmt_money(flt(order.get("total_taxes_and_charges")), currency=order.currency),
        "billing_address": address_text(customer, BILLING_ADDRESS_TYPE),
        "service_address": service_address(customer),
        **subscription_view(order),
        # The Summer Special's own wording wins
        **authorise_view(order),
        **owner_view(company, order),
    }