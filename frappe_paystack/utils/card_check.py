"""
A card check: a small charge that proves a new card and saves it.

It bills no document. Its Payment Log is linked to the Customer, the checkout
page sees it as a one-line unpaid order, and the money is booked as an
unallocated advance Payment Entry, which the customer's next invoice can take.
"""

from typing import Any

import frappe
from frappe import _
from frappe.utils import flt, fmt_money, getdate, nowdate

LOG_DOCTYPE = "Paystack Payment Log"
CARD_CHECK_DOCTYPE = "Customer"


def is_card_check(log: Any) -> bool:
    return log.linked_doctype == CARD_CHECK_DOCTYPE


def card_check_order(log: Any) -> frappe._dict:
    """What the checkout and its checks read in place of an invoice."""
    amount = flt(log.amount)
    line = frappe._dict(
        item_code=_("Card check"),
        item_name=_("Card check"),
        description=_("We charge {0} to check your card. It comes off your next invoice.").format(
            fmt_money(amount, currency=log.currency)
        ),
        qty=1,
        amount=amount,
    )
    return frappe._dict(
        doctype=CARD_CHECK_DOCTYPE,
        name=log.linked_docname,
        customer=log.linked_docname,
        company=log.company,
        currency=log.currency,
        conversion_rate=1,
        status="Unpaid",
        docstatus=1,
        posting_date=getdate(log.creation or nowdate()),
        title=_("Card check"),
        items=[line],
        total=amount,
        grand_total=amount,
    )


def open_card_check(customer: str, amount: float) -> str | None:
    """A card check for this customer and amount that can still be paid, so a second tap reuses it."""
    for name in frappe.get_all(
        LOG_DOCTYPE,
        filters={
            "linked_doctype": CARD_CHECK_DOCTYPE,
            "linked_docname": customer,
            "status": "Pending",
            "amount": flt(amount),
        },
        pluck="name",
        order_by="creation desc",
    ):
        if not frappe.get_doc(LOG_DOCTYPE, name).is_expired():
            return name
    return None


def make_card_check_link(customer: str, company: str, amount: float) -> str:
    """
    Return the checkout path for a card check, reusing an open one.

    For a caller that has checked the session user owns the customer. The card
    is always saved: proving and keeping it is the point.
    """
    if flt(amount) <= 0:
        frappe.throw(_("Set the card check amount to more than zero."))

    name = open_card_check(customer, amount)
    if not name:
        log = frappe.new_doc(LOG_DOCTYPE)
        log.company = company
        log.linked_doctype = CARD_CHECK_DOCTYPE
        log.linked_docname = customer
        log.amount = flt(amount)
        log.currency = frappe.get_cached_value("Company", company, "default_currency")
        log.status = "Pending"
        log.save_card = 1
        log.insert(ignore_permissions=True)
        name = log.name
    return f"/paystack-checkout/{name}"


def receiving_account(company: str, settings: dict) -> str:
    """Where invoice payments land, the Paystack Payment Gateway Account's, so a card check lands there too."""
    from frappe_paystack.utils.payment_request import gateway_account

    account = gateway_account(company)
    return (account and frappe.db.get_value("Payment Gateway Account", account, "payment_account")) or settings.get(
        "suspense_account"
    )


def book_customer_advance(log: Any, settings: dict) -> str:
    """Book the card check as money received from the customer for no invoice yet: an unallocated advance."""
    from erpnext.accounts.party import get_party_account

    entry = frappe.new_doc("Payment Entry")
    entry.payment_type = "Receive"
    entry.company = log.company
    entry.posting_date = log.payment_date or nowdate()
    entry.mode_of_payment = settings.get("mode_of_payment")
    entry.party_type = CARD_CHECK_DOCTYPE
    entry.party = log.linked_docname
    entry.paid_from = get_party_account(CARD_CHECK_DOCTYPE, log.linked_docname, log.company)
    entry.paid_amount = entry.received_amount = flt(log.amount_paid or log.amount)
    entry.reference_no = log.payment_reference or log.name
    entry.reference_date = log.payment_date or nowdate()
    entry.remarks = f"Card check. Auto-created from Paystack Payment Log {log.name}"
    entry.setup_party_account_field()
    entry.set_missing_values()
    # After set_missing_values, which would put the mode of payment's own account here
    entry.paid_to = receiving_account(log.company, settings)
    entry.paid_to_account_currency = frappe.get_cached_value("Account", entry.paid_to, "account_currency")
    entry.flags.ignore_permissions = True
    entry.insert()
    entry.submit()
    return entry.name

