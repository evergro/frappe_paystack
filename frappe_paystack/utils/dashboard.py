"""
The queries behind the management cards and charts of the Paystack Dashboard (spec 009).

Each whitelisted method is a Custom Number Card `method` or the `method` of a Dashboard Chart Source,
and refuses anyone without a dashboard role. The `get_...` functions hold the query and are tested.
"""

from typing import Any

import frappe
from frappe import _
from frappe.query_builder import DocType
from frappe.query_builder.functions import Max
from frappe.utils import add_days, add_months, date_diff, flt, get_first_day, getdate, nowdate
from frappe.utils.data import get_timespan_date_range

from frappe_paystack.api import REFUND_ROLES, check_gateway_role
from frappe_paystack.frappe_paystack.doctype.paystack_customer_authorization import (
    paystack_customer_authorization as authorizations,
)
from frappe_paystack.utils.subscription import (
    PAYMENT_LOG,
    SALES_INVOICE,
    auto_charge_companies,
    collectable_card,
)

DASHBOARD_ROLES = REFUND_ROLES

# Payment Log statuses that mean the money was captured (setup.CAPTURED_STATUSES, kept in step).
CAPTURED_STATUSES = ("Processed", "Needs Attention", "Completed", "Partially Refunded", "Refunded")

SAVED_CARD = "Saved card"
PAYMENT_LINK = "Payment link"
CARD_CHECK = "Card check"
PAYMENT_METHODS = (SAVED_CARD, PAYMENT_LINK, CARD_CHECK)
COLLECTION_PERIODS = {"today": "Today", "this week": "This week", "this month": "This month"}

AGE_BUCKETS = (("0–30 days", 1, 30), ("31–60 days", 31, 60), ("61+ days", 61, None))
REMINDER_LEVELS = (1, 2, 3)
LINK_MONTHS = 6
RECENT_LOGIN_DAYS = 30

ENDED_SUBSCRIPTION_STATUSES = ("Cancelled", "Completed")
OPEN_REFERRAL_STATUS = "Pending"
CUSTOMER_REFERRAL = "Customer Referral"


def check_dashboard_role() -> None:
    """Refuse anyone who is neither an Accounts Manager nor a System Manager."""
    # check_gateway_role checks the same two roles, the ones that already move money.
    check_gateway_role(_("Only an Accounts Manager or a System Manager can read the Paystack Dashboard."))


def make_card(value: float, fieldtype: str = "Int", route: list | None = None) -> dict:
    """Return what a Custom Number Card renders, with the list it opens when clicked."""
    card = {"value": value, "fieldtype": fieldtype}
    if route:
        card["route"] = route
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
        filters={"status": ["in", CAPTURED_STATUSES], "payment_date": ["between", [start, end]]},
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
        filters={"docstatus": 1, "is_return": 0, "outstanding_amount": [">", 0], "due_date": ["<", today]},
        fields=["due_date", "outstanding_amount"],
        order_by=None,
    )
    totals = {label: 0.0 for label, _first, _last in AGE_BUCKETS}
    for row in rows:
        totals[get_age_bucket(date_diff(today, row.due_date))] += flt(row.outstanding_amount)
    return totals


@frappe.whitelist()
def get_overdue_card(**kwargs) -> dict:
    """Card: what overdue invoices still owe, the sum of the overdue-by-age chart."""
    check_dashboard_role()
    return make_card(sum(get_overdue_by_age().values()), "Currency", route=["List", SALES_INVOICE])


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
        filters={"party_type": "Customer", "status": ["not in", ENDED_SUBSCRIPTION_STATUSES]},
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


def count_consented_cards() -> int:
    """Return how many saved cards can be charged with nobody present: usable and with recurring consent."""
    names = frappe.get_all(
        authorizations.AUTHORIZATION_DOCTYPE,
        filters={"active": 1, "reusable": 1, "recurring_consent": 1},
        pluck="name",
        order_by=None,
    )
    return sum(
        1
        for name in names
        if not frappe.get_cached_doc(authorizations.AUTHORIZATION_DOCTYPE, name).has_expired()
    )


@frappe.whitelist()
def get_consented_cards_card(**kwargs) -> dict:
    """Card: saved cards with recurring consent that can still be charged."""
    check_dashboard_role()
    return make_card(count_consented_cards(), route=["List", authorizations.AUTHORIZATION_DOCTYPE])


def get_open_dunnings_by_level() -> dict:
    """Return how many submitted, unresolved Dunnings sit at each reminder level."""
    dunning = DocType("Dunning")
    row = DocType("Overdue Payment")
    rows = (
        frappe.qb.from_(dunning)
        .join(row)
        .on((row.parent == dunning.name) & (row.parenttype == "Dunning"))
        .select(dunning.name, Max(row.dunning_level).as_("level"))
        .where((dunning.docstatus == 1) & (dunning.status == "Unresolved"))
        .groupby(dunning.name)
    ).run(as_dict=True)

    counts = dict.fromkeys(REMINDER_LEVELS, 0)
    for found in rows:
        level = min(max(int(found.level or 1), REMINDER_LEVELS[0]), REMINDER_LEVELS[-1])
        counts[level] += 1
    return counts


@frappe.whitelist()
def get_open_dunnings_chart(**kwargs) -> dict:
    """Chart: open reminders by level."""
    check_dashboard_role()
    counts = get_open_dunnings_by_level()
    labels = [_("Level {0}").format(level) for level in counts]
    return make_chart(labels, {"Open reminders": list(counts.values())})


def get_late_fees_collected() -> float:
    """Return the late fees collected: the Dunning deductions on submitted receipts, as ERPNext books them."""
    deduction = DocType("Payment Entry Deduction")
    entry = DocType("Payment Entry")
    dunning = DocType("Dunning")
    paid = (
        frappe.qb.from_(deduction)
        .join(entry)
        .on(entry.name == deduction.parent)
        .join(dunning)
        .on(dunning.name == deduction.dunning)
        .select(deduction.amount)
        .where(
            (entry.docstatus == 1)
            & (entry.payment_type == "Receive")
            & (deduction.account == dunning.income_account)
            & (deduction.amount < 0)
        )
    ).run(pluck=True)
    return -sum(flt(amount) for amount in paid)


@frappe.whitelist()
def get_late_fees_collected_card(**kwargs) -> dict:
    """Card: late fees customers have paid."""
    check_dashboard_role()
    return make_card(get_late_fees_collected(), "Currency", route=["List", "Payment Entry"])


def get_saved_card_requests() -> set:
    """Return the Payment Requests a saved card was charged on, which no customer was sent."""
    return set(
        frappe.get_all(
            PAYMENT_LOG,
            filters={"customer_authorization": ["is", "set"], "payment_request": ["is", "set"]},
            pluck="payment_request",
            order_by=None,
        )
    )


def get_links_sent_vs_paid(months: int = LINK_MONTHS, today: str | None = None) -> dict:
    """
    Return, for each of the last months, the Paystack payment links made and how many of them are paid.

    By creation: ERPNext leaves the request's transaction date empty.
    """
    first_month = get_first_day(add_months(getdate(today or nowdate()), 1 - months))
    rows = frappe.get_all(
        "Payment Request",
        filters={
            "payment_gateway": "Paystack",
            "docstatus": [">", 0],
            "creation": [">=", first_month],
        },
        fields=["name", "creation", "status"],
        order_by=None,
    )
    saved_card_requests = get_saved_card_requests()
    months_shown = [add_months(first_month, offset) for offset in range(months)]
    sent = dict.fromkeys(months_shown, 0)
    paid = dict.fromkeys(months_shown, 0)
    for row in rows:
        month = get_first_day(row.creation)
        if month in sent and row.name not in saved_card_requests:
            sent[month] += 1
            paid[month] += row.status == "Paid"
    return {
        "labels": [month.strftime("%b") for month in months_shown],
        "sent": list(sent.values()),
        "paid": list(paid.values()),
    }


@frappe.whitelist()
def get_links_sent_vs_paid_chart(**kwargs) -> dict:
    """Chart: payment links emailed against links paid, by month."""
    check_dashboard_role()
    links = get_links_sent_vs_paid()
    return {
        "labels": links["labels"],
        "datasets": [
            {"name": _("Sent"), "values": links["sent"]},
            {"name": _("Paid"), "values": links["paid"]},
        ],
    }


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


@frappe.whitelist()
def get_portal_customers_card(**kwargs) -> dict:
    """Card: customers who can log in to the portal."""
    check_dashboard_role()
    return make_card(len(get_portal_customers()), route=["List", "Customer"])


@frappe.whitelist()
def get_recent_portal_logins_card(**kwargs) -> dict:
    """Card: customers who logged in to the portal in the last 30 days."""
    check_dashboard_role()
    since = add_days(nowdate(), -RECENT_LOGIN_DAYS)
    return make_card(len(get_portal_customers(logged_in_since=since)), route=["List", "User"])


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
