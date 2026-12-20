"""
The management number cards and charts of the Paystack Dashboard (spec 009), and where the optional
referral card sits on the workspace.

`setup.create_dashboard_widgets` creates them on install and on every migrate. Custom cards and charts
read `utils/dashboard.py`. A Custom card names a doctype only so Frappe shows it to whoever can read
that doctype; the method itself checks the dashboard roles.
"""

import json

import frappe

from frappe_paystack.utils.dashboard import (
    CAPTURED_STATUSES,
    CUSTOMER_REFERRAL,
    DASHBOARD_ROLES,
    OPEN_REFERRAL_STATUS,
    has_referrals,
)

WORKSPACE = "Paystack Dashboard"
PAYMENT_LOG = "Paystack Payment Log"
SALES_INVOICE = "Sales Invoice"
DUNNING = "Dunning"
PAYMENT_REQUEST = "Payment Request"
CUSTOMER = "Customer"
AUTHORIZATION = "Paystack Customer Authorization"
METHODS = "frappe_paystack.utils.dashboard."

# Payment Log statuses whose money is still with Paystack or was paid out; a full refund left nothing.
PAYOUT_STATUSES = [status for status in CAPTURED_STATUSES if status != "Refunded"]

REFERRAL_CARD = "Open Referrals"
REFERRAL_BLOCK = {
    "id": "psPortal2",
    "type": "number_card",
    "data": {"number_card_name": REFERRAL_CARD, "col": 4},
}
# The referral card goes straight after this block.
REFERRAL_AFTER_BLOCK = "psPortal1"


def collected_card(name: str, timespan: str) -> dict:
    """Return a card summing what Paystack captured in the timespan."""
    return {
        "name": name,
        "document_type": PAYMENT_LOG,
        "function": "Sum",
        "aggregate_function_based_on": "amount_paid",
        "filters_json": json.dumps(
            [
                [PAYMENT_LOG, "status", "in", list(CAPTURED_STATUSES)],
                [PAYMENT_LOG, "payment_date", "Timespan", timespan],
            ]
        ),
    }


def custom_card(name: str, method: str, document_type: str, is_money: bool = False) -> dict:
    """Return a card whose number a method in utils/dashboard.py works out."""
    card = {
        "name": name,
        "type": "Custom",
        "method": METHODS + method,
        "document_type": document_type,
    }
    if not is_money:
        # A new Number Card takes the site's default currency, and Desk then shows a count as money.
        card["currency"] = ""
    return card


MANAGEMENT_CARDS = [
    collected_card("Paystack Collected Today", "today"),
    collected_card("Paystack Collected This Week", "this week"),
    collected_card("Paystack Collected This Month", "this month"),
    {
        "name": "Invoices Outstanding",
        "document_type": SALES_INVOICE,
        "function": "Sum",
        "aggregate_function_based_on": "outstanding_amount",
        "filters_json": json.dumps(
            [
                [SALES_INVOICE, "docstatus", "=", 1],
                [SALES_INVOICE, "is_return", "=", 0],
                [SALES_INVOICE, "outstanding_amount", ">", 0],
            ]
        ),
    },
    {
        # Past the due date is read in the browser, so the card and the list it opens use today's date.
        "name": "Invoices Overdue",
        "document_type": SALES_INVOICE,
        "function": "Sum",
        "aggregate_function_based_on": "outstanding_amount",
        "filters_json": json.dumps(
            [
                [SALES_INVOICE, "docstatus", "=", 1],
                [SALES_INVOICE, "is_return", "=", 0],
                [SALES_INVOICE, "outstanding_amount", ">", 0],
            ]
        ),
        "dynamic_filters_json": json.dumps([[SALES_INVOICE, "due_date", "<", "frappe.datetime.get_today()"]]),
    },
    {
        # A card that expired earlier this year still counts until the year ends: expiry has no date field.
        "name": "Paystack Consented Cards",
        "document_type": AUTHORIZATION,
        "filters_json": json.dumps(
            [
                [AUTHORIZATION, "active", "=", 1],
                [AUTHORIZATION, "reusable", "=", 1],
                [AUTHORIZATION, "recurring_consent", "=", 1],
            ]
        ),
        "dynamic_filters_json": json.dumps(
            [
                [
                    AUTHORIZATION,
                    "exp_year",
                    ">=",
                    'frappe.datetime.get_today().split("-")[0]',
                ]
            ]
        ),
    },
    {
        # The log has no failure date; it is not edited again after it is marked Failed.
        "name": "Paystack Failed Charges (7 Days)",
        "document_type": PAYMENT_LOG,
        "filters_json": json.dumps(
            [
                [PAYMENT_LOG, "status", "=", "Failed"],
                [PAYMENT_LOG, "modified", "Timespan", "last 7 days"],
            ]
        ),
    },
    {
        "name": "Late Fees Raised",
        "document_type": DUNNING,
        "function": "Sum",
        "aggregate_function_based_on": "dunning_fee",
        "filters_json": json.dumps([[DUNNING, "docstatus", "=", 1], [DUNNING, "dunning_fee", ">", 0]]),
    },
    {
        # A late fee counts as collected once its Dunning is Resolved, which ERPNext sets on full payment.
        "name": "Late Fees Collected",
        "document_type": DUNNING,
        "function": "Sum",
        "aggregate_function_based_on": "dunning_fee",
        "filters_json": json.dumps(
            [
                [DUNNING, "docstatus", "=", 1],
                [DUNNING, "status", "=", "Resolved"],
                [DUNNING, "dunning_fee", ">", 0],
            ]
        ),
    },
    {
        "name": "Customers Service Paused",
        "document_type": CUSTOMER,
        "filters_json": json.dumps([[CUSTOMER, "_user_tags", "like", "%Service Paused%"]]),
    },
    {
        "name": "Paystack Awaiting Payout",
        "document_type": PAYMENT_LOG,
        "function": "Sum",
        "aggregate_function_based_on": "amount_paid",
        "filters_json": json.dumps(
            [
                [PAYMENT_LOG, "status", "in", PAYOUT_STATUSES],
                [PAYMENT_LOG, "settlement", "is", "not set"],
            ]
        ),
    },
    custom_card("Customers with Portal Login", "get_portal_customers_card", CUSTOMER),
    custom_card("Customers Logged In (30 Days)", "get_recent_portal_logins_card", CUSTOMER),
]


def get_referral_card() -> dict:
    """
    Return the Open Referrals card: a list count with the portal, else a Custom card that shows 0.

    The card exists on every site; the workspace shows it only where the portal's doctype exists.
    """
    if not has_referrals():
        return custom_card(REFERRAL_CARD, "get_open_referrals_card", CUSTOMER)
    return {
        "name": REFERRAL_CARD,
        "document_type": CUSTOMER_REFERRAL,
        "filters_json": json.dumps([[CUSTOMER_REFERRAL, "status", "=", OPEN_REFERRAL_STATUS]]),
    }


def get_management_cards() -> list[dict]:
    """Return every management card, with the referral card suited to this site."""
    return [*MANAGEMENT_CARDS, get_referral_card()]


def custom_chart(name: str, chart_type: str = "Bar", is_money: bool = False) -> dict:
    """Return a chart drawn from the Dashboard Chart Source of the same name."""
    chart = {
        "chart_name": name,
        "chart_type": "Custom",
        "source": name,
        "type": chart_type,
        "filters_json": "[]",
        "roles": [{"role": role} for role in DASHBOARD_ROLES],
    }
    if not is_money:
        # Like a Number Card, a new chart takes the site's default currency and shows counts as money.
        chart["currency"] = ""
    return chart


def group_by_chart(
    name: str, document_type: str, group_by: str, filters: list, chart_type: str = "Bar"
) -> dict:
    """Return a chart that counts the rows a list filter finds, grouped by one field."""
    return {
        "chart_name": name,
        "chart_type": "Group By",
        "document_type": document_type,
        "group_by_type": "Count",
        "group_by_based_on": group_by,
        "type": chart_type,
        "currency": "",
        "filters_json": json.dumps(filters),
        "roles": [{"role": role} for role in DASHBOARD_ROLES],
    }


MANAGEMENT_CHARTS = [
    custom_chart("Paystack Collected by Method", is_money=True),
    custom_chart("Overdue by Age", is_money=True),
    custom_chart("Customers on Auto-Charge", "Donut"),
    # Counts that a filter can say are Group By charts on the list they count.
    group_by_chart(
        "Open Dunnings by Level",
        DUNNING,
        "dunning_type",
        [[DUNNING, "docstatus", "=", 1], [DUNNING, "status", "=", "Unresolved"]],
    ),
    group_by_chart(
        "Payment Links Sent vs Paid",
        PAYMENT_REQUEST,
        "status",
        [
            [PAYMENT_REQUEST, "payment_gateway", "=", "Paystack"],
            [PAYMENT_REQUEST, "docstatus", ">", 0],
        ],
    ),
]


def is_referral_card_shown(workspace) -> bool:
    """Report whether the workspace carries the referral card."""
    return any(row.number_card_name == REFERRAL_CARD for row in workspace.number_cards)


def get_content_with_referral(content: list) -> list:
    """Return the workspace blocks with the referral card after the portal login cards."""
    blocks = [block for block in content if block.get("id") != REFERRAL_BLOCK["id"]]
    ids = [block.get("id") for block in blocks]
    position = ids.index(REFERRAL_AFTER_BLOCK) + 1 if REFERRAL_AFTER_BLOCK in ids else len(blocks)
    return blocks[:position] + [REFERRAL_BLOCK] + blocks[position:]


def sync_referral_card() -> None:
    """
    Show the Open Referrals card only where the portal's Customer Referral doctype exists.

    A migrate re-imports the workspace file only when it changes, and this runs after that import.
    """
    if not frappe.db.exists("Workspace", WORKSPACE):
        return

    workspace = frappe.get_doc("Workspace", WORKSPACE)
    wanted = has_referrals()
    if is_referral_card_shown(workspace) == wanted:
        return

    content = json.loads(workspace.content or "[]")
    if wanted:
        workspace.append("number_cards", {"number_card_name": REFERRAL_CARD, "label": REFERRAL_CARD})
        content = get_content_with_referral(content)
    else:
        workspace.number_cards = [
            row for row in workspace.number_cards if row.number_card_name != REFERRAL_CARD
        ]
        content = [block for block in content if block.get("id") != REFERRAL_BLOCK["id"]]

    workspace.content = json.dumps(content)
    workspace.flags.ignore_permissions = True
    workspace.save()
