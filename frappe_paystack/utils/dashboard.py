"""
The queries behind the management cards and charts of the Paystack Dashboard (spec 009).

Each whitelisted method is a Custom Number Card `method` or the `method` of a Dashboard Chart Source,
and refuses anyone without a dashboard role. The `get_...` functions hold the query and are tested.
"""

from typing import Any

import frappe
from frappe import _
from frappe.query_builder import DocType
from frappe.utils import (
    add_days,
    date_diff,
    flt,
    getdate,
    nowdate,
)
from frappe.utils.data import get_timespan_date_range

from frappe_paystack.api import REFUND_ROLES, check_gateway_role
from frappe_paystack.utils.subscription import (
    PAYMENT_LOG,
    SALES_INVOICE,
    auto_charge_companies,
    collectable_card,
)

DASHBOARD_ROLES = REFUND_ROLES

# Payment Log statuses that mean the money was captured (setup.CAPTURED_STATUSES, kept in step).
CAPTURED_STATUSES = (
    "Processed",
    "Needs Attention",
    "Completed",
    "Partially Refunded",
    "Refunded",
)

SAVED_CARD = "Saved card"
PAYMENT_LINK = "Payment link"
CARD_CHECK = "Card check"
PAYMENT_METHODS = (SAVED_CARD, PAYMENT_LINK, CARD_CHECK)
COLLECTION_PERIODS = {
    "today": "Today",
    "this week": "This week",
    "this month": "This month",
}

AGE_BUCKETS = (("0–30 days", 1, 30), ("31–60 days", 31, 60), ("61+ days", 61, None))
RECENT_LOGIN_DAYS = 30

ENDED_SUBSCRIPTION_STATUSES = ("Cancelled", "Completed")
OPEN_REFERRAL_STATUS = "Pending"
CUSTOMER_REFERRAL = "Customer Referral"


def check_dashboard_role() -> None:
    """Refuse anyone who is neither an Accounts Manager nor a System Manager."""
    # check_gateway_role checks the same two roles, the ones that already move money.
    check_gateway_role(_("Only an Accounts Manager or a System Manager can read the Paystack Dashboard."))


def make_card(value: float, fieldtype: str = "Int", route: list | None = None, route_options=None) -> dict:
    """Return what a Custom Number Card renders, with the list it opens when clicked."""
    card = {"value": value, "fieldtype": fieldtype}
    if route:
        card["route"] = route
        card["route_options"] = route_options or {}
    return card


def make_chart(labels: list, datasets: dict) -> dict:
    """Return chart data: one label per bar, one named dataset per series."""
    return {
        "labels": [_(label) for label in labels],
        "datasets": [{"name": _(name), "values": values} for name, values in datasets.items()],
    }


def get_payment_method(row: Any) -> str:
    """Name how a captured payment was made: saved card, the portal's card check, else a checkout link."""
    if row.customer_authorization:
        return SAVED_CARD
    if row.linked_doctype == "Customer":
        return CARD_CHECK
    return PAYMENT_LINK


def get_collected_by_method(timespan: str) -> dict:
    """Return the money captured in the timespan, by how it was paid."""
    start, end = get_timespan_date_range(timespan)
    rows = frappe.get_all(
        PAYMENT_LOG,
        filters={
            "status": ["in", CAPTURED_STATUSES],
            "payment_date": ["between", [start, end]],
        },
        fields=["amount_paid", "customer_authorization", "linked_doctype"],
        order_by=None,
    )
    totals = dict.fromkeys(PAYMENT_METHODS, 0.0)
    for row in rows:
        totals[get_payment_method(row)] += flt(row.amount_paid)
    return totals


@frappe.whitelist()
def get_collected_by_method_chart(**kwargs) -> dict:
    """Chart: money collected today, this week and this month, one bar series per payment method."""
    check_dashboard_role()
    totals = {timespan: get_collected_by_method(timespan) for timespan in COLLECTION_PERIODS}
    datasets = {
        method: [totals[timespan][method] for timespan in COLLECTION_PERIODS] for method in PAYMENT_METHODS
    }
    return make_chart(list(COLLECTION_PERIODS.values()), datasets)


def get_age_bucket(days_overdue: int) -> str | None:
    """Return the label of the age bucket for this many days past due, or None when not yet overdue."""
    for label, first_day, last_day in AGE_BUCKETS:
        if days_overdue >= first_day and (last_day is None or days_overdue <= last_day):
            return label
    return None


def get_overdue_by_age(today: str | None = None) -> dict:
    """Return the outstanding amount of overdue invoices, by days past their due date."""
    today = getdate(today or nowdate())
    rows = frappe.get_all(
        SALES_INVOICE,
        filters={
            "docstatus": 1,
            "is_return": 0,
            "outstanding_amount": [">", 0],
            "due_date": ["<", today],
        },
        fields=["due_date", "outstanding_amount"],
        order_by=None,
    )
    totals = {label: 0.0 for label, _first, _last in AGE_BUCKETS}
    for row in rows:
        totals[get_age_bucket(date_diff(today, row.due_date))] += flt(row.outstanding_amount)
    return totals


@frappe.whitelist()
def get_overdue_by_age_chart(**kwargs) -> dict:
    """Chart: what overdue invoices still owe, by age."""
    check_dashboard_role()
    totals = get_overdue_by_age()
    return make_chart(list(totals), {"Outstanding": list(totals.values())})


def get_subscribers() -> set:
    """Return (customer, company) for every customer with a Subscription that has not ended."""
    rows = frappe.get_all(
        "Subscription",
        filters={
            "party_type": "Customer",
            "status": ["not in", ENDED_SUBSCRIPTION_STATUSES],
        },
        fields=["party", "company"],
        order_by=None,
    )
    return {(row.party, row.company) for row in rows}


def get_auto_charge_split() -> dict:
    """Return how many subscribers the noon job will charge, and how many it will not (spec 006 rules)."""
    companies = set(auto_charge_companies())
    subscriptions = get_subscribers()
    on_auto_charge = {
        customer
        for customer, company in subscriptions
        if company in companies and collectable_card(frappe._dict(customer=customer, company=company))
    }
    subscribers = {customer for customer, _company in subscriptions}
    return {"Yes": len(on_auto_charge), "No": len(subscribers - on_auto_charge)}


@frappe.whitelist()
def get_auto_charge_chart(**kwargs) -> dict:
    """Chart: subscribers on auto-charge against those who are not."""
    check_dashboard_role()
    split = get_auto_charge_split()
    return make_chart(list(split), {"Subscribers": list(split.values())})


def get_portal_customers(logged_in_since: str | None = None) -> set:
    """Return the enabled customers with a Contact whose enabled Website User can log in to the portal."""
    customer = DocType("Customer")
    link = DocType("Dynamic Link")
    contact = DocType("Contact")
    user = DocType("User")
    query = (
        frappe.qb.from_(link)
        .join(contact)
        .on((contact.name == link.parent) & (link.parenttype == "Contact"))
        .join(user)
        .on(user.name == contact.user)
        .join(customer)
        .on(customer.name == link.link_name)
        .select(link.link_name)
        .distinct()
        .where(
            (link.link_doctype == "Customer")
            & (user.enabled == 1)
            & (user.user_type == "Website User")
            & (customer.disabled == 0)
        )
    )
    if logged_in_since:
        query = query.where(user.last_login >= logged_in_since)
    return set(query.run(pluck=True))


def make_portal_card(customers: set) -> dict:
    """Return a card that opens the Customer list narrowed to exactly the customers it counts."""
    # A customer's login lives in Contact and User, so no Customer filter can say it; the names can.
    return make_card(
        len(customers),
        route=["List", "Customer"],
        route_options={"name": ["in", sorted(customers)]},
    )


@frappe.whitelist()
def get_portal_customers_card(**kwargs) -> dict:
    """Card: customers who can log in to the portal."""
    check_dashboard_role()
    return make_portal_card(get_portal_customers())


@frappe.whitelist()
def get_recent_portal_logins_card(**kwargs) -> dict:
    """Card: customers who logged in to the portal in the last 30 days."""
    check_dashboard_role()
    since = add_days(nowdate(), -RECENT_LOGIN_DAYS)
    return make_portal_card(get_portal_customers(logged_in_since=since))


def has_referrals() -> bool:
    """Report whether the Evergro portal's Customer Referral doctype is on this site."""
    return bool(frappe.db.exists("DocType", CUSTOMER_REFERRAL))


def count_open_referrals() -> int:
    """Return the referrals still waiting for the friend to sign up, or 0 without the portal."""
    if not has_referrals():
        return 0
    return frappe.db.count(CUSTOMER_REFERRAL, {"status": OPEN_REFERRAL_STATUS})


@frappe.whitelist()
def get_open_referrals_card(**kwargs) -> dict:
    """Card: referrals whose friend has not signed up yet."""
    check_dashboard_role()
    return make_card(count_open_referrals(), route=["List", CUSTOMER_REFERRAL])
