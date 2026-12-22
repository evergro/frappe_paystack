"""Registers Paystack as a standard Payment Gateway, on install and from patches."""

import json
from typing import Any

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_field
from payments.utils import create_payment_gateway

GATEWAY_DOCTYPE = "Paystack Gateway Setting"
MODE_OF_PAYMENT = "Paystack"

PAYMENT_LOG = "Paystack Payment Log"
REFUND_LOG = "Paystack Refund Log"
RECONCILIATION_LOG = "Paystack Reconciliation Log"

ERROR_LOG = "Error Log"
INTEGRATION_REQUEST = "Integration Request"
SETTLEMENT = "Paystack Settlement"

NUMBER_CARD = "Number Card"
DASHBOARD_CHART = "Dashboard Chart"

# The Payment Gateway Account message ERPNext ships; replacing it loses no staff edit.
ERPNEXT_DEFAULT_MESSAGE = "Please click on the link below to make your payment"
PAYMENT_REQUEST_MESSAGE_FILE = "payment_request_message.html"

# The receipt Notification; created switched off so a site starts sending only when staff enable it.
RECEIPT_NOTIFICATION = "Payment Received - Thank You"
RECEIPT_SUBJECT = "Evergro Landscapers: Receipt {{ doc.name }} for your payment"
RECEIPT_MODES = ("EFT", "Bank Transfer", "Paystack")
RECEIPT_CONDITION = (
    'doc.payment_type == "Receive" and doc.party_type == "Customer" '
    f"and doc.mode_of_payment in {RECEIPT_MODES!r}"
)
# A condition sees only the document, and Frappe 15.130 refuses a document's flags. An opt-out is therefore a blank
# receipt recipient (utils.notification_settings), and the condition holds no clause for it.
RECEIPT_FLAG_CLAUSE = " and not doc.flags.is_receipt_opted_out"

# Error Log title prefix the unreviewed-errors card counts by.
ERROR_TITLE_PREFIX = "Paystack"

# Payment Log statuses that mean the money was captured.
CAPTURED_STATUSES = [
    "Processed",
    "Needs Attention",
    "Completed",
    "Partially Refunded",
    "Refunded",
]

# The workspace's number cards, each counting outstanding work.
NUMBER_CARDS = [
    {
        "name": "Paystack Awaiting Settlement",
        "document_type": PAYMENT_LOG,
        "filters_json": json.dumps(
            [
                [PAYMENT_LOG, "status", "=", "Processed"],
                [PAYMENT_LOG, "payment_entry", "is", "not set"],
            ]
        ),
    },
    {
        "name": "Paystack Failed Payments",
        "document_type": PAYMENT_LOG,
        "filters_json": json.dumps([[PAYMENT_LOG, "status", "=", "Failed"]]),
    },
    {
        "name": "Paystack Reconciliation Mismatches",
        "document_type": RECONCILIATION_LOG,
        "filters_json": json.dumps([[RECONCILIATION_LOG, "status", "=", "Mismatch"]]),
    },
    {
        "name": "Paystack Refunds Pending",
        "document_type": REFUND_LOG,
        "filters_json": json.dumps([[REFUND_LOG, "status", "=", "Pending"]]),
    },
    {
        # Rejected signatures, throttled webhooks and refused calls file one of these.
        "name": "Paystack Failed API Calls",
        "document_type": INTEGRATION_REQUEST,
        "filters_json": json.dumps(
            [
                [INTEGRATION_REQUEST, "integration_request_service", "=", "Paystack"],
                [INTEGRATION_REQUEST, "status", "=", "Failed"],
            ]
        ),
    },
    {
        # Counts unseen Error Logs titled "Paystack ...".
        "name": "Paystack Errors Unreviewed",
        "document_type": ERROR_LOG,
        "filters_json": json.dumps(
            [
                [ERROR_LOG, "method", "like", f"{ERROR_TITLE_PREFIX}%"],
                [ERROR_LOG, "seen", "=", 0],
            ]
        ),
    },
    {
        # A settlement with no journal entry is money still in suspense.
        "name": "Paystack Payouts Not Booked",
        "document_type": SETTLEMENT,
        "filters_json": json.dumps([[SETTLEMENT, "journal_entry", "is", "not set"]]),
    },
    {
        # Captures the settlement retry gave up on.
        "name": "Paystack Needs Attention",
        "document_type": PAYMENT_LOG,
        "filters_json": json.dumps([[PAYMENT_LOG, "status", "=", "Needs Attention"]]),
    },
]

DASHBOARD_CHARTS: list[dict[str, Any]] = [
    {
        "chart_name": "Paystack Payments Captured",
        "chart_type": "Sum",
        "document_type": PAYMENT_LOG,
        "based_on": "payment_date",
        "value_based_on": "amount_paid",
        "timespan": "Last Month",
        "time_interval": "Daily",
        "timeseries": 1,
        "type": "Line",
        "filters_json": json.dumps([[PAYMENT_LOG, "status", "in", CAPTURED_STATUSES]]),
    },
    {
        "chart_name": "Paystack Payments by Status",
        "chart_type": "Group By",
        "document_type": PAYMENT_LOG,
        "group_by_based_on": "status",
        "group_by_type": "Count",
        "type": "Donut",
        "filters_json": "[]",
    },
]

# POS Settings fields for a phone payment.
POS_INVOICE_FIELDS = [
    {
        "fieldname": "contact_mobile",
        "label": "Mobile No",
        "fieldtype": "Data",
        "read_only": 0,
    },
    {
        "fieldname": "contact_email",
        "label": "Email",
        "fieldtype": "Data",
        "read_only": 0,
    },
    {
        "fieldname": "request_for_payment",
        "label": "Request for Payment",
        "fieldtype": "Button",
        "read_only": 0,
    },
]

PAYMENT_TYPES = "Cash\nBank\nGeneral\nPhone\nEmail"


def ensure_email_payment_type() -> None:
    """Add Email to the Mode of Payment type options, through a Property Setter."""
    frappe.make_property_setter(
        {
            "doctype": "Mode of Payment",
            "fieldname": "type",
            "property": "options",
            "value": PAYMENT_TYPES,
            "property_type": "Text",
        },
        is_system_generated=False,
    )

    # Makes Email available to a save in the same request.
    frappe.clear_cache(doctype="Mode of Payment")


def ensure_pos_request_for_payment_field() -> None:
    """Add the button POS Invoice's script listens for, which ERPNext 15.128 no longer ships and POS Settings refuses to list without."""
    create_custom_field(
        "POS Invoice",
        {
            "fieldname": "request_for_payment",
            "label": "Request for Payment",
            "fieldtype": "Button",
            "insert_after": "contact_mobile",
        },
        ignore_validate=True,
    )


def ensure_pos_contact_email_field() -> None:
    """Add the contact_email field POS Invoice holds a one-off address in."""
    create_custom_field(
        "POS Invoice",
        {
            "fieldname": "contact_email",
            "label": "Email",
            "fieldtype": "Data",
            "options": "Email",
            "insert_after": "contact_mobile",
        },
        ignore_validate=True,
    )


def ensure_mode_of_payment(pos_enabled: bool = False) -> str:
    """
    Create the 'Paystack' Mode of Payment if it does not already exist.

    pos_enabled types the mode "Phone". Returns the mode name.
    """
    if not frappe.db.exists("Mode of Payment", MODE_OF_PAYMENT):
        mop = frappe.get_doc(
            {
                "doctype": "Mode of Payment",
                "mode_of_payment": MODE_OF_PAYMENT,
                "enabled": 1,
                "type": "Phone" if pos_enabled else "General",
            }
        )
        mop.flags.ignore_permissions = True
        mop.insert()
    return MODE_OF_PAYMENT


def setup_pos_payment_mode(company: str, suspense_account: str, channel: str = "Email") -> str:
    """
    Wire the Paystack Mode of Payment up for the POS counter.

    The Mode of Payment Account uses the same account as the gateway. Returns
    the Mode of Payment name.
    """
    if channel not in ("Phone", "Email"):
        frappe.throw(_("Unsupported POS payment channel: {0}").format(channel))

    ensure_email_payment_type()
    ensure_mode_of_payment(pos_enabled=True)

    mop = frappe.get_doc("Mode of Payment", MODE_OF_PAYMENT)
    mop.type = channel

    # POS matches a tender to the gateway by account.
    existing = [row for row in mop.accounts if row.company == company]
    if existing:
        for row in existing:
            row.default_account = suspense_account
    else:
        mop.append("accounts", {"company": company, "default_account": suspense_account})

    mop.flags.ignore_permissions = True
    mop.save()

    ensure_pos_invoice_fields()
    ensure_pos_contact_email_field()
    set_gateway_account_channel(company, channel)
    return mop.name


def set_gateway_account_channel(company: str, channel: str) -> None:
    """Pin the Payment Gateway Account's payment_channel to the POS channel."""
    name = frappe.db.get_value(
        "Payment Gateway Account", {"payment_gateway": "Paystack", "company": company}, "name"
    )
    if name:
        frappe.db.set_value("Payment Gateway Account", name, "payment_channel", channel)


def ensure_pos_invoice_fields() -> None:
    """
    Expose the payment fields on the POS screen, in order.

    POS renders invoice_fields in table order, so the table is rewritten with
    these fields first and the site's own rows after them.
    """
    ensure_pos_request_for_payment_field()
    settings = frappe.get_single("POS Settings")
    ours = [field["fieldname"] for field in POS_INVOICE_FIELDS]

    kept = [row for row in settings.invoice_fields if row.fieldname not in ours]
    settings.invoice_fields = []

    for field in POS_INVOICE_FIELDS:
        settings.append("invoice_fields", field)
    for row in kept:
        # append() keeps an idx a row already carries.
        settings.append("invoice_fields", {**row.as_dict(), "idx": None})

    settings.flags.ignore_permissions = True
    settings.save()


CARD_DEFAULTS = {
    "type": "Document Type",
    "function": "Count",
    "is_public": 1,
    "show_percentage_stats": 0,
    "method": "",
    "filters_json": "[]",
    "dynamic_filters_json": "[]",
    "aggregate_function_based_on": "",
}
CHART_DEFAULTS = {
    "is_public": 1,
    "source": "",
    "document_type": "",
    "group_by_type": "Count",
    "group_by_based_on": "",
    "filters_json": "[]",
}


def ensure_widget(doctype: str, name: str, values: dict[str, Any], defaults: dict, update: bool) -> None:
    """Create a card or chart, and with `update` bring an existing one back to the definition."""
    exists = frappe.db.exists(doctype, name)
    if exists and not update:
        return

    if exists and frappe.db.get_value(doctype, name, "document_type") != values.get("document_type", ""):
        # The document type cannot be edited once set, so a card for another list is made again.
        frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)
        exists = False

    doc = frappe.get_doc(doctype, name) if exists else frappe.new_doc(doctype)
    doc.update({**defaults, **values})
    doc.flags.ignore_permissions = True
    doc.save()


def ensure_number_cards(cards: list[dict[str, Any]] = NUMBER_CARDS, update: bool = False) -> None:
    """
    Create the number cards the Paystack workspace refers to.

    The first cards keep whatever filters staff gave them. The management cards are made again from
    their definition on every migrate (`update`), so a click always opens the list the card counts.
    """
    for card in cards:
        ensure_widget(NUMBER_CARD, card["name"], {"label": card["name"], **card}, CARD_DEFAULTS, update)


def ensure_dashboard_charts(charts: list[dict[str, Any]] = DASHBOARD_CHARTS, update: bool = False) -> None:
    """Create the charts the Paystack workspace refers to; `update` is as in `ensure_number_cards`."""
    for chart in charts:
        ensure_widget(DASHBOARD_CHART, chart["chart_name"], chart, CHART_DEFAULTS, update)


def create_dashboard_widgets() -> None:
    """Create everything the Paystack workspace renders beyond its links."""
    # Imported here: the management queries import the payment code, which imports this module.
    from frappe_paystack.dashboard_widgets import (
        MANAGEMENT_CHARTS,
        get_management_cards,
    )

    ensure_number_cards()
    ensure_dashboard_charts()
    ensure_number_cards(get_management_cards(), update=True)
    ensure_dashboard_charts(MANAGEMENT_CHARTS, update=True)
    # Open Dunnings by Level is a Group By chart now, so its Custom source is gone.
    frappe.delete_doc_if_exists("Dashboard Chart Source", "Open Dunnings by Level", force=True)
    frappe.delete_doc_if_exists("Dashboard Chart Source", "Payment Links Sent vs Paid", force=True)


def after_migrate() -> None:
    """Create any dashboard card a new version added, and place the optional referral card."""
    from frappe_paystack.dashboard_widgets import sync_referral_card
    from frappe_paystack.utils.reminder_notices import ensure_reminder_records

    ensure_reminder_records()
    create_dashboard_widgets()
    sync_referral_card()


def after_install() -> None:
    """Register Paystack as a standard Payment Gateway on app install."""
    from frappe_paystack.utils.reminder_notices import ensure_reminder_records

    ensure_mode_of_payment()
    ensure_email_payment_type()
    create_payment_gateway_record()
    create_payment_gateway_accounts_for_existing_settings()
    create_dashboard_widgets()
    ensure_message_fields_keep_jinja()
    ensure_message_is_code_editor()
    ensure_payment_request_message()
    ensure_receipt_notification()
    ensure_reminder_records()


def default_payment_request_message() -> str:
    """Return the payment request email this app ships."""
    path = frappe.get_app_path("frappe_paystack", "templates", "emails", PAYMENT_REQUEST_MESSAGE_FILE)
    return frappe.read_file(path)


def ensure_message_fields_keep_jinja() -> None:
    """
    Stop Frappe sanitising the payment request message on save.

    Sanitising moves Jinja tags that sit between table rows, which breaks the template.
    """
    for doctype in ("Payment Gateway Account", "Payment Request"):
        frappe.make_property_setter(
            {
                "doctype": doctype,
                "fieldname": "message",
                "property": "ignore_xss_filter",
                "value": "1",
                "property_type": "Check",
            },
            is_system_generated=False,
        )
        frappe.clear_cache(doctype=doctype)


def ensure_message_is_code_editor() -> None:
    """Show the account's Default Payment Request Message as an HTML code editor.

    A display change on the standard field, so staff edit the Jinja HTML with highlighting.
    """
    for property_name, value in (("fieldtype", "Code"), ("options", "HTML")):
        frappe.make_property_setter(
            {
                "doctype": "Payment Gateway Account",
                "fieldname": "message",
                "property": property_name,
                "value": value,
                "property_type": "Select" if property_name == "fieldtype" else "Text",
            },
            is_system_generated=False,
        )
    frappe.clear_cache(doctype="Payment Gateway Account")


def ensure_receipt_obeys_notification_settings() -> None:
    """Take the flag clause an earlier release added out of the receipt condition, unless staff changed it."""
    if not frappe.db.exists("Notification", RECEIPT_NOTIFICATION):
        return

    condition = (frappe.db.get_value("Notification", RECEIPT_NOTIFICATION, "condition") or "").strip()
    if condition == RECEIPT_CONDITION + RECEIPT_FLAG_CLAUSE:
        frappe.db.set_value("Notification", RECEIPT_NOTIFICATION, "condition", RECEIPT_CONDITION)


def ensure_receipt_notification() -> None:
    """Create the payment receipt Notification when missing, never changing one staff edited."""
    if frappe.db.exists("Notification", RECEIPT_NOTIFICATION):
        return

    path = frappe.get_app_path("frappe_paystack", "templates", "emails", "payment_received.html")
    notification = frappe.get_doc(
        {
            "doctype": "Notification",
            "name": RECEIPT_NOTIFICATION,
            "subject": RECEIPT_SUBJECT,
            "document_type": "Payment Entry",
            "event": "Submit",
            "channel": "Email",
            "enabled": 0,
            "message_type": "HTML",
            "message": frappe.read_file(path),
            # The receipt keeps its PDF (spec 061 Decision 35)
            "attach_print": 1,
            "condition": RECEIPT_CONDITION,
            "recipients": [{"receiver_by_document_field": "contact_email"}],
        }
    )
    notification.insert(ignore_permissions=True)


def apply_default_payment_request_message() -> None:
    """Replace every Paystack account's payment request email with the one this app ships.

    `ensure_payment_request_message` keeps a message staff wrote; run this (bench execute) to replace it."""
    for account in frappe.get_all(
        "Payment Gateway Account", filters={"payment_gateway": "Paystack"}, pluck="name", order_by="name"
    ):
        frappe.db.set_value("Payment Gateway Account", account, "message", default_payment_request_message())


def ensure_payment_request_message() -> None:
    """Give each Paystack Payment Gateway Account the default email, unless staff wrote their own."""
    for account in frappe.get_all(
        "Payment Gateway Account",
        filters={"payment_gateway": "Paystack"},
        fields=["name", "message"],
    ):
        if (account.message or "").strip() in ("", ERPNEXT_DEFAULT_MESSAGE):
            frappe.db.set_value(
                "Payment Gateway Account",
                account.name,
                "message",
                default_payment_request_message(),
            )


def create_payment_gateway_record() -> None:
    """Register 'Paystack' as a Payment Gateway via the payments app helper."""
    create_payment_gateway("Paystack", settings=GATEWAY_DOCTYPE)


def update_payment_gateway_controller(setting_name: str) -> None:
    """Point the Payment Gateway controller at a Paystack Gateway Setting."""
    if frappe.db.exists("Payment Gateway", "Paystack"):
        pg = frappe.get_doc("Payment Gateway", "Paystack")
        pg.gateway_controller = setting_name
        pg.flags.ignore_permissions = True
        pg.flags.ignore_links = True
        pg.save()


def create_payment_gateway_account(
    company: str,
    suspense_account: str,
    currency: str = "NGN",
) -> str:
    """Create or update the Paystack Payment Gateway Account for a company."""
    pga_name = frappe.db.get_value(
        "Payment Gateway Account",
        {
            "payment_gateway": "Paystack",
            "company": company,
        },
        "name",
    )

    if pga_name:
        pga = frappe.get_doc("Payment Gateway Account", pga_name)
        pga.payment_account = suspense_account
        pga.currency = currency
        pga.flags.ignore_permissions = True
        pga.save()
        return pga_name

    pga = frappe.get_doc(
        {
            "doctype": "Payment Gateway Account",
            "payment_gateway": "Paystack",
            "payment_account": suspense_account,
            "currency": currency,
            "company": company,
            "is_default": 1,
            "message": default_payment_request_message(),
        }
    )
    pga.flags.ignore_permissions = True
    pga.insert()
    return pga.name


def create_payment_gateway_accounts_for_existing_settings() -> None:
    """Create a Payment Gateway Account per enabled Paystack Gateway Setting."""
    settings = frappe.get_all(
        "Paystack Gateway Setting",
        filters={"enabled": 1},
        fields=["name", "company", "suspense_account", "currency"],
    )

    for s in settings:
        update_payment_gateway_controller(s.name)
        if s.suspense_account:
            create_payment_gateway_account(
                company=s.company,
                suspense_account=s.suspense_account,
                currency=s.currency or "NGN",
            )


def find_replacement_setting(removed_setting: str) -> str:
    """
    Return the setting best placed to take over the Payment Gateway.

    An enabled setting is preferred; a disabled one still resolves.
    """
    return frappe.db.get_value(
        GATEWAY_DOCTYPE,
        {"name": ["!=", removed_setting]},
        "name",
        order_by="enabled desc, modified desc",
    )


def retire_payment_gateway() -> None:
    """Delete the Payment Gateway record once no setting is left."""
    frappe.delete_doc("Payment Gateway", "Paystack", force=True, ignore_permissions=True)
    frappe.clear_document_cache("Payment Gateway", "Paystack")


def repoint_payment_gateway_controller(removed_setting: str) -> None:
    """
    Move the Payment Gateway off a setting that is being deleted.

    It moves to a replacement setting, or the gateway record is retired.
    """
    if not frappe.db.exists("Payment Gateway", "Paystack"):
        return

    current = frappe.db.get_value("Payment Gateway", "Paystack", "gateway_controller")
    if current != removed_setting:
        return

    replacement = find_replacement_setting(removed_setting)
    if not replacement:
        retire_payment_gateway()
        return

    update_payment_gateway_controller(replacement)
