"""The late fee as a line on the invoice, by cancelling and amending it (spec 010).

Only an invoice nobody has paid anything on is amended, and every doubt means no: the reminder then falls
back to a Dunning that carries the fee (spec 008).
"""

from typing import Any

import frappe
from frappe import _
from frappe.utils import flt, getdate

from frappe_paystack.utils.attempts import (
    RETRYABLE_STATUSES,
    is_retirable,
    last_transaction,
    open_requests,
    retire_request,
)
from frappe_paystack.utils.customer_emails import SKIP_EMAIL_FLAG
from frappe_paystack.utils.overdue_collection import SETTLED_LOG_STATUSES
from frappe_paystack.utils.stale_links import remove_unpaid_links
from frappe_paystack.utils.subscription import PAYMENT_LOG, SALES_INVOICE

LATE_FEE_ITEM = "Late Fee"
# Rounded totals move an invoice by up to half a unit of the currency
ROUNDING_TOLERANCE = 0.51
UNPAID_LOG_STATUSES = ("Pending", "Failed")
PAYMENT_ROW_FIELDS = ("payment_term", "description", "due_date", "mode_of_payment", "invoice_portion")


def has_late_fee_line(doc: Any) -> bool:
    return any(row.item_code == LATE_FEE_ITEM for row in doc.items)


def get_late_fee_amount(doc: Any) -> float:
    return sum(flt(row.amount) for row in doc.items if row.item_code == LATE_FEE_ITEM)


def is_amendable(doc: Any) -> bool:
    """Report whether the invoice may be cancelled and amended: nothing paid, nothing on the way, no fee."""
    return not has_late_fee_line(doc) and is_unpaid(doc)


def is_unpaid(doc: Any) -> bool:
    if doc.docstatus != 1 or doc.is_return or doc.is_pos:
        return False
    return (
        is_whole_amount_outstanding(doc)
        and not has_payment_record(doc)
        and not has_paid_request(doc)
        and not has_paystack_money(doc)
    )


def is_whole_amount_outstanding(doc: Any) -> bool:
    total = flt(doc.rounded_total) or flt(doc.grand_total)
    return (
        flt(doc.outstanding_amount) > 0
        and flt(doc.outstanding_amount) == total
        and not flt(doc.total_advance)
    )


def has_payment_record(doc: Any) -> bool:
    """A payment, journal or credit note on the invoice, or unallocated money from the customer since it."""
    reference = {"reference_doctype": SALES_INVOICE, "reference_name": doc.name, "docstatus": ["<", 2]}
    journal = {"reference_type": SALES_INVOICE, "reference_name": doc.name, "docstatus": ["<", 2]}
    credit_note = {"return_against": doc.name, "docstatus": ["<", 2]}
    unallocated = {
        "payment_type": "Receive",
        "party_type": "Customer",
        "party": doc.customer,
        "unallocated_amount": [">", 0],
        "posting_date": [">=", doc.posting_date],
        "docstatus": ["<", 2],
    }
    return bool(
        frappe.db.exists("Payment Entry Reference", reference)
        or frappe.db.exists("Journal Entry Account", journal)
        or frappe.db.exists(SALES_INVOICE, credit_note)
        or frappe.db.exists("Payment Entry", unallocated)
    )


def has_paid_request(doc: Any) -> bool:
    requests = frappe.get_all(
        "Payment Request",
        filters={"reference_doctype": SALES_INVOICE, "reference_name": doc.name, "docstatus": 1},
        pluck="status",
    )
    return any(status != "Requested" for status in requests)


def has_paystack_money(doc: Any) -> bool:
    """Money a log records, or money Paystack holds that no webhook told us about.

    When Paystack cannot be asked, the error stops this invoice and tomorrow's run tries again."""
    logs = frappe.get_all(
        PAYMENT_LOG,
        filters={"linked_doctype": SALES_INVOICE, "linked_docname": doc.name},
        fields=["name", "company", "status", "amount_paid", "payment_entry", "payment_reference"],
    )
    for log in logs:
        if log.status in SETTLED_LOG_STATUSES or log.status not in UNPAID_LOG_STATUSES:
            return True
        if flt(log.amount_paid) or log.payment_entry:
            return True
        transaction = last_transaction(log)
        if transaction and transaction.get("status") not in RETRYABLE_STATUSES:
            return True
    return False


def ensure_late_fee_item(company: str) -> None:
    """The standard service Item the fee row uses."""
    if frappe.db.exists("Item", LATE_FEE_ITEM):
        return
    item_group = frappe.db.get_single_value("Stock Settings", "item_group") or "Services"
    frappe.get_doc(
        {
            "doctype": "Item",
            "item_code": LATE_FEE_ITEM,
            "item_name": LATE_FEE_ITEM,
            "item_group": item_group if frappe.db.exists("Item Group", item_group) else "All Item Groups",
            "stock_uom": frappe.db.get_single_value("Stock Settings", "stock_uom") or "Nos",
            "is_stock_item": 0,
            "is_sales_item": 1,
            "is_purchase_item": 0,
            "description": _("Late fee on an overdue invoice"),
        }
    ).insert(ignore_permissions=True)


def retire_open_links(doc: Any) -> None:
    """Close what could still take the old amount. A request Paystack may be paying stops the amendment."""
    from frappe_paystack.utils.payment_reminders import close_earlier_links

    for request in open_requests(doc):
        if not is_retirable(request):
            frappe.throw(_("A payment on {0} may be in progress.").format(doc.name))
        retire_request(request.name)
    close_earlier_links(doc.name, "")


def get_amended_copy(doc: Any, fee: float, fee_percent: float) -> Any:
    """The invoice again, with the fee row last and the same dates, subscription and payment terms."""
    company = frappe.get_cached_value(
        "Company", doc.company, ["default_income_account", "cost_center"], as_dict=True
    )
    if not company.default_income_account:
        frappe.throw(
            _("Set Default Income Account on Company {0} to collect a late fee.").format(doc.company)
        )
    ensure_late_fee_item(doc.company)
    amended = frappe.copy_doc(doc)
    amended.update(
        {
            "amended_from": doc.name,
            "docstatus": 0,
            "status": "Draft",
            "set_posting_time": 1,
            "allocate_advances_automatically": 0,
            "outstanding_amount": 0,
            # The due date is the old invoice's, which the customer's terms ("Due on Receipt") may refuse
            "ignore_default_payment_terms_template": 1,
        }
    )
    # A percent would take the fee's share off the fee too
    if flt(doc.additional_discount_percentage):
        amended.update({"additional_discount_percentage": 0, "discount_amount": flt(doc.discount_amount)})
    amended.set("advances", [])
    amended.set("payment_schedule", [])
    for row in doc.payment_schedule:
        amended.append("payment_schedule", {field: row.get(field) for field in PAYMENT_ROW_FIELDS})
    amended.append(
        "items",
        {
            "item_code": LATE_FEE_ITEM,
            "item_name": LATE_FEE_ITEM,
            "description": _("Late fee ({0}%)").format(f"{flt(fee_percent):g}"),
            "qty": 1,
            "rate": fee,
            "income_account": company.default_income_account,
            "cost_center": company.cost_center,
        },
    )
    return amended


def amend_with_late_fee(doc: Any, fee_percent: float) -> Any:
    """Cancel the invoice and submit its amendment with the fee. The caller runs it in a savepoint.

    The submit email is skipped: the reminder is the one message the customer gets."""
    precision = frappe.get_precision(SALES_INVOICE, "outstanding_amount")
    fee = flt(flt(doc.outstanding_amount) * flt(fee_percent) / 100, precision)
    if fee <= 0:
        frappe.throw(_("The late fee of {0} is nothing.").format(doc.name))
    # Whoever calls, money on the invoice would be lost with the old one
    if not is_unpaid(doc):
        frappe.throw(_("{0} has a payment on it, so it cannot be amended with a late fee.").format(doc.name))
    # Locks the invoice, so a payment cannot be booked against it while it is replaced
    frappe.db.get_value(SALES_INVOICE, doc.name, "name", for_update=True)
    retire_open_links(doc)
    amended = get_amended_copy(doc, fee, fee_percent)
    doc.reload()
    doc.flags.ignore_permissions = True
    doc.flags.ignore_links = True
    doc.cancel()
    remove_unpaid_links(SALES_INVOICE, doc.name)
    amended.flags.ignore_permissions = True
    amended.flags[SKIP_EMAIL_FLAG] = True
    amended.insert()
    check_total(doc, amended, fee)
    amended.submit()
    add_comments(doc, amended, fee)
    return amended


def check_total(old: Any, amended: Any, fee: float) -> None:
    """Fail loudly near the cause when the amendment is not the old total plus the fee."""
    difference = flt(amended.grand_total) - flt(old.grand_total)
    if abs(difference - fee) > ROUNDING_TOLERANCE:
        frappe.throw(
            _("The amended {0} would be {1} more, not the late fee of {2}. It was not changed.").format(
                old.name, difference, fee
            )
        )
    if (getdate(amended.posting_date), getdate(amended.due_date)) != (
        getdate(old.posting_date),
        getdate(old.due_date),
    ):
        frappe.throw(_("The amended {0} changed its dates. It was not changed.").format(old.name))


def add_comments(old: Any, amended: Any, fee: float) -> None:
    amount = frappe.format_value(fee, {"fieldtype": "Currency"})
    old.add_comment(
        "Comment",
        _(
            "Unpaid at the third reminder, so it was cancelled and replaced by {0} with a late fee of {1}."
        ).format(amended.name, amount),
    )
    amended.add_comment(
        "Comment",
        _("Amends {0}: the late fee of {1} was added because it was still unpaid.").format(old.name, amount),
    )
