"""
Payment reminders: a Dunning for each overdue invoice, three levels, a late fee on the third (spec 008).

The days, the fee percent and the switch are on Paystack Gateway Setting. ERPNext numbers the level
itself (`dunning_level` on the Overdue Payment row), so a reminder is never sent twice.
"""

from typing import Any

import frappe
from erpnext.accounts.doctype.dunning.dunning import get_payment_schedule_outstanding
from frappe import _
from frappe.utils import (
    add_days,
    add_to_date,
    date_diff,
    flt,
    get_datetime,
    getdate,
    now_datetime,
    nowdate,
)

from frappe_paystack.api import make_payment_link
from frappe_paystack.utils import log_error_for
from frappe_paystack.utils.customer_emails import customer_email
from frappe_paystack.utils.customer_kind import is_commercial
from frappe_paystack.utils.late_fee_amendment import (
    amend_with_late_fee,
    get_late_fee_amount,
    has_late_fee_line,
    is_amendable,
)
from frappe_paystack.utils.notification_settings import INVOICES, is_email_allowed
from frappe_paystack.utils.recorded_email import send_recorded_email
from frappe_paystack.utils.overdue_collection import (
    LINK_IN_USE_MINUTES,
    SETTLED_LOG_STATUSES,
    get_overdue_card,
)
from frappe_paystack.utils.subscription import (
    COLLECTABLE_STATUSES,
    COLLECTION_LIMIT,
    GATEWAY_DOCTYPE,
    PAYMENT_LOG,
    SALES_INVOICE,
    auto_charge_companies,
    get_lookback_days,
)

DUNNING = "Dunning"
LEVEL_DAY_FIELDS = (
    "first_reminder_days",
    "second_reminder_days",
    "third_reminder_days",
)
FEE_LEVEL = len(LEVEL_DAY_FIELDS)
TEMPLATE = "frappe_paystack/templates/emails/payment_reminder.html"
SUBJECTS = {
    1: "Reminder: invoice {0} is overdue | {1}",
    2: "Second reminder: invoice {0} is overdue | {1}",
    3: "Final reminder: invoice {0} is overdue and a late fee applies | {1}",
}
SETTING_FIELDS = (*LEVEL_DAY_FIELDS, "late_fee_percent", "service_pause_days")


def get_reminder_settings(company: str) -> Any:
    """Return the reminder settings of the company's enabled gateway, or None when reminders are off."""
    return frappe.db.get_value(
        GATEWAY_DOCTYPE,
        {"enabled": 1, "company": company, "send_payment_reminders": 1},
        list(SETTING_FIELDS),
        as_dict=True,
    )


def get_reminder_companies() -> list[str]:
    """Return the companies whose enabled gateway has Send Payment Reminders ticked."""
    companies = frappe.get_all(
        GATEWAY_DOCTYPE,
        filters={"enabled": 1, "send_payment_reminders": 1},
        pluck="company",
        order_by=None,
    )
    return sorted({company for company in companies if company})


def get_due_invoices(company: str, settings: Any) -> list[str]:
    """Return unpaid invoices past their first reminder day, within the look-back window, oldest first."""
    today = nowdate()
    return frappe.get_all(
        SALES_INVOICE,
        filters={
            "company": company,
            "docstatus": 1,
            "is_return": 0,
            "status": ["in", list(COLLECTABLE_STATUSES)],
            "outstanding_amount": [">", 0],
            "due_date": [
                "between",
                [
                    add_days(today, -get_lookback_days(company) + 1),
                    add_days(today, -settings.first_reminder_days),
                ],
            ],
        },
        pluck="name",
        order_by="due_date asc",
        limit=COLLECTION_LIMIT,
    )


def get_reminders_sent(invoice: str) -> list[Any]:
    """Return the posting dates of the invoice's submitted Dunnings, oldest first."""
    parents = frappe.get_all(
        "Overdue Payment",
        filters={"sales_invoice": invoice, "docstatus": 1},
        pluck="parent",
    )
    if not parents:
        return []
    return sorted(
        getdate(date)
        for date in frappe.get_all(
            DUNNING,
            filters={"name": ["in", parents], "docstatus": 1},
            pluck="posting_date",
        )
    )


def get_next_level(doc: Any, settings: Any) -> int | None:
    """Return the reminder level due today for the invoice, or None when none is due."""
    # An amended invoice already carries the third reminder's fee
    if has_late_fee_line(doc):
        return None
    sent = get_reminders_sent(doc.name)
    level = len(sent) + 1
    if level > FEE_LEVEL or (sent and sent[-1] >= getdate(nowdate())):
        return None
    if date_diff(nowdate(), doc.due_date) < settings.get(LEVEL_DAY_FIELDS[level - 1]):
        return None
    return level


def is_payment_in_progress(doctype: str, name: str) -> bool:
    """Report whether a payment for the document is booked, being booked, or a pay link was just touched."""
    logs = frappe.get_all(
        PAYMENT_LOG,
        filters={
            "linked_doctype": doctype,
            "linked_docname": name,
            "status": ["in", [*SETTLED_LOG_STATUSES, "Pending"]],
        },
        fields=["status", "modified"],
    )
    recent = add_to_date(now_datetime(), minutes=-LINK_IN_USE_MINUTES)
    return any(
        log.status in SETTLED_LOG_STATUSES or get_datetime(log.modified) > recent
        for log in logs
    )


def has_failed_charge(doctype: str, name: str) -> bool:
    """Report whether a charge to a saved card was declined, or sent and never answered."""
    logs = frappe.get_all(
        PAYMENT_LOG,
        filters={
            "linked_doctype": doctype,
            "linked_docname": name,
            "customer_authorization": ["is", "set"],
        },
        fields=["status", "modified"],
    )
    stale = add_to_date(now_datetime(), minutes=-LINK_IN_USE_MINUTES)
    return any(
        log.status == "Failed"
        or (log.status == "Pending" and get_datetime(log.modified) < stale)
        for log in logs
    )


def is_card_charge_expected(doc: Any) -> bool:
    """Report whether collection will charge this invoice to the customer's card, so no reminder is due."""
    if doc.company not in auto_charge_companies() or not get_overdue_card(doc):
        return False
    return not has_failed_charge(doc.doctype, doc.name)


def get_late_fee(doc: Any, outstanding: float, settings: Any) -> float:
    """Return the late fee: the fee percent of what is outstanding, in the invoice's currency."""
    precision = frappe.get_precision(DUNNING, "dunning_fee")
    return flt(flt(outstanding) * flt(settings.late_fee_percent) / 100, precision)


def get_overdue_rows(doc: Any) -> list[dict]:
    """Return one Overdue Payment row for each payment term of the invoice that is overdue and unpaid."""
    schedule = frappe.get_all(
        "Payment Schedule",
        filters={"parent": doc.name, "parenttype": SALES_INVOICE},
        fields=[
            "name",
            "idx",
            "due_date",
            "outstanding",
            "payment_term",
            "payment_amount",
            "invoice_portion",
            "mode_of_payment",
        ],
    )
    outstanding = get_payment_schedule_outstanding(doc, schedule)
    return [
        {
            "sales_invoice": doc.name,
            "payment_schedule": row.name,
            "payment_term": row.payment_term,
            "mode_of_payment": row.mode_of_payment,
            "due_date": row.due_date,
            "payment_amount": row.payment_amount,
            "invoice_portion": row.invoice_portion,
            "outstanding": outstanding[row.name],
        }
        for row in schedule
        if getdate(row.due_date) < getdate(nowdate()) and outstanding[row.name] > 0
    ]


def create_dunning(doc: Any, level: int, settings: Any) -> Any:
    """Raise and submit the Dunning for an invoice. The third carries the late fee."""
    rows = get_overdue_rows(doc)
    if not rows:
        frappe.throw(
            _("{0} has no overdue payment term to remind about.").format(doc.name)
        )

    income_account = frappe.db.get_value(
        "Company", doc.company, "default_income_account"
    )
    fee = (
        get_late_fee(doc, sum(row["outstanding"] for row in rows), settings)
        if level == FEE_LEVEL
        else 0
    )
    if fee and not income_account:
        frappe.throw(
            _(
                "Set Default Income Account on Company {0} to collect a late fee."
            ).format(doc.company)
        )

    dunning = frappe.get_doc(
        {
            "doctype": DUNNING,
            "company": doc.company,
            "customer": doc.customer,
            "posting_date": nowdate(),
            "currency": doc.currency,
            "conversion_rate": flt(doc.conversion_rate) or 1,
            "income_account": income_account,
            "cost_center": frappe.db.get_value("Company", doc.company, "cost_center"),
            "dunning_fee": fee,
            "rate_of_interest": 0,
            "overdue_payments": rows,
        }
    )
    dunning.flags.ignore_permissions = True
    dunning.insert()
    dunning.submit()
    return dunning


def is_reminder_wanted(doc: Any) -> bool:
    """Report whether the invoice should be reminded about now, whatever the level."""
    return not (
        is_payment_in_progress(doc.doctype, doc.name) or is_card_charge_expected(doc)
    )


def get_pay_url(doc: Any, target: Any) -> str | None:
    """Return the checkout link for the Dunning or amended invoice, or None for a customer who pays by EFT."""
    if is_commercial(doc.customer, doc.company):
        return None
    return make_payment_link(target)


def render_reminder(
    doc: Any, dunning: Any, level: int, settings: Any, pay_url: str | None
) -> str:
    """Render the reminder at this level. Without a Dunning the fee is the invoice's own line."""
    context = {
        "doc": doc,
        "level": level,
        "overdue_days": date_diff(nowdate(), doc.due_date),
        "fee": flt(dunning.dunning_fee) if dunning else get_late_fee_amount(doc),
        "fee_percent": f"{flt(settings.late_fee_percent):g}",
        "fee_days": settings.get(LEVEL_DAY_FIELDS[FEE_LEVEL - 1]),
        "pause_days": settings.service_pause_days,
        "payable_amount": flt(dunning.grand_total) if dunning else flt(doc.outstanding_amount),
        "pay_url": pay_url,
        "replaces": doc.amended_from if dunning is None else None,
    }
    return frappe.render_template(
        TEMPLATE, context
    )  # nosemgrep - constant template path


def send_reminder(
    doc: Any, dunning: Any, level: int, settings: Any, recipient: str
) -> None:
    """Email the reminder with the invoice PDF. The link pays the Dunning, or the amended invoice itself."""
    target = dunning or doc
    send_recorded_email(
        recipients=recipient,
        subject=_(SUBJECTS[level]).format(doc.name, doc.company),
        message=render_reminder(
            doc, dunning, level, settings, get_pay_url(doc, target)
        ),
        attachments=[frappe.attach_print(doc.doctype, doc.name, file_name=doc.name)],
        reference_doctype=target.doctype,
        reference_name=target.name,
    )


def close_earlier_links(invoice: str, new_dunning: str) -> list[str]:
    """Delete the unpaid pay links of the invoice's earlier reminders, so only the newest link works."""
    from frappe_paystack.utils.stale_links import delete_unpaid_logs

    earlier = [
        name
        for name in frappe.get_all(
            "Overdue Payment",
            filters={"sales_invoice": invoice, "docstatus": 1},
            pluck="parent",
        )
        if name != new_dunning
    ]
    if not earlier:
        return []
    logs = frappe.get_all(
        PAYMENT_LOG,
        filters={
            "linked_doctype": DUNNING,
            "linked_docname": ["in", earlier],
            "status": "Pending",
            "payment_entry": ["is", "not set"],
        },
        fields=[
            "name",
            "company",
            "payment_reference",
            "payment_request",
            "amount_paid",
        ],
    )
    # Never a log holding money: delete_unpaid_logs keeps one Paystack has a payment for.
    return delete_unpaid_logs([log for log in logs if not flt(log.amount_paid)])


def remind_invoice(invoice: str, settings: Any) -> str | None:
    """Raise and email the invoice's next reminder and return its Dunning, or None when none goes out."""
    doc = frappe.get_doc(SALES_INVOICE, invoice)
    level = get_next_level(doc, settings)
    if not level or not is_reminder_wanted(doc):
        return None
    recipient = customer_email(doc)
    if not recipient:
        return None

    if level == FEE_LEVEL and is_amendable(doc):
        return remind_with_amendment(doc, settings, recipient)
    dunning = create_dunning(doc, level, settings)
    close_earlier_links(doc.name, dunning.name)
    # A customer who switched reminders off still owes the late fee, so the Dunning is raised and not emailed.
    if is_email_allowed(doc.customer, INVOICES):
        send_reminder(doc, dunning, level, settings, recipient)
    return dunning.name


def remind_with_amendment(doc: Any, settings: Any, recipient: str) -> str:
    """The third reminder of an unpaid invoice: amend it with the fee, then tell the customer."""
    amended = amend_with_late_fee(doc, settings.late_fee_percent)
    # A customer who switched reminders off still owes the fee, so the invoice is amended and not emailed.
    if is_email_allowed(amended.customer, INVOICES):
        send_reminder(amended, None, FEE_LEVEL, settings, recipient)
    return amended.name


def send_payment_reminders() -> None:
    """Remind every overdue invoice of the opted-in companies. A failure is logged against its invoice."""
    session_user = frappe.session.user
    try:
        frappe.set_user(
            "Administrator"
        )  # nosemgrep - the scheduled job needs a system user
        for company in get_reminder_companies():
            settings = get_reminder_settings(company)
            for invoice in get_due_invoices(company, settings):
                remind_with_savepoint(invoice, settings)
        # Imported here because the pause reads this module's settings.
        from frappe_paystack.utils.service_pause import update_service_pauses

        update_service_pauses()
    finally:
        frappe.set_user(
            session_user
        )  # nosemgrep - restores the caller the job started as


def remind_with_savepoint(invoice: str, settings: Any) -> None:
    """Run one invoice's reminder so a failure rolls back only that invoice."""
    savepoint = "payment_reminder"
    frappe.db.savepoint(savepoint)
    try:
        remind_invoice(invoice, settings)
    except Exception:  # noqa: BLE001 - one failed reminder is logged and the run carries on
        traceback = frappe.get_traceback()
        frappe.db.rollback(save_point=savepoint)
        log_error_for(
            title=f"Paystack payment reminder failed: {invoice}",
            message=traceback,
            reference_doctype=SALES_INVOICE,
            reference_name=invoice,
        )
