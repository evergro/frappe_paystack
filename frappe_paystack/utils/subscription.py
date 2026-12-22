"""
Collecting an ERPNext Subscription's invoices from a card the customer saved.

ERPNext raises the invoices; this module collects what they bill, for a gateway
whose merchant opted in.
"""

from typing import Any, Optional

import frappe
from frappe import _
from frappe.utils import add_days, nowdate

from frappe_paystack.api import charge_saved_card
from frappe_paystack.frappe_paystack.doctype.paystack_customer_authorization import (
    paystack_customer_authorization as authorizations,
)
from frappe_paystack.utils import log_error_for
from frappe_paystack.utils.attempts import PaymentInProgress
from frappe_paystack.utils.card_charge import resolve_unanswered_charges
from frappe_paystack.utils.customer_kind import is_commercial

SALES_INVOICE = "Sales Invoice"
PAYMENT_LOG = "Paystack Payment Log"
GATEWAY_DOCTYPE = "Paystack Gateway Setting"

# Submitted invoice statuses that still owe money.
COLLECTABLE_STATUSES = ("Unpaid", "Overdue", "Partly Paid")

# Payment Log statuses that mean a collection is in flight or settled.
CLAIMED_LOG_STATUSES = (
    "Pending",
    "Processed",
    "Needs Attention",
    "Completed",
    "Partially Refunded",
    "Refunded",
)

# Days after its due date an invoice is still retried, when the gateway setting is empty.
DEFAULT_LOOKBACK_DAYS = 60

# The hour of the day, site time, the collection runs. hooks.py schedules it and the card notice names it.
COLLECTION_HOUR = 12

# Seconds a collection may run. Each charge can take Paystack 30 seconds, and no invoice is left out.
COLLECTION_TIMEOUT = 4 * 60 * 60


def auto_charge_companies() -> list:
    """Return companies whose gateway asks for subscription invoices to be collected."""
    companies = frappe.get_all(
        GATEWAY_DOCTYPE,
        filters={"enabled": 1, "auto_charge_subscriptions": 1},
        pluck="company",
        order_by=None,
    )
    return sorted({company for company in companies if company})


def get_lookback_days(company: str) -> int:
    """Return how many days after its due date a document is still collected (Paystack Gateway Setting)."""
    days = frappe.db.get_value(GATEWAY_DOCTYPE, {"enabled": 1, "company": company}, "collection_lookback_days")
    return int(days or DEFAULT_LOOKBACK_DAYS)


def collectable_invoices(company: str) -> list:
    """Return the subscription invoices a company may charge today."""
    today = nowdate()
    return frappe.get_all(
        SALES_INVOICE,
        filters={
            "company": company,
            "docstatus": 1,
            "subscription": ["is", "set"],
            "status": ["in", list(COLLECTABLE_STATUSES)],
            "outstanding_amount": [">", 0],
            "due_date": ["between", [add_days(today, -get_lookback_days(company) + 1), today]],
        },
        pluck="name",
        order_by="due_date asc, name asc",
    )


def has_open_collection(invoice: str) -> bool:
    """Report whether this invoice already has a collection in flight or settled."""
    return bool(
        frappe.db.exists(
            PAYMENT_LOG,
            {
                "linked_doctype": SALES_INVOICE,
                "linked_docname": invoice,
                "status": ["in", list(CLAIMED_LOG_STATUSES)],
            },
        )
    )


def collectable_card(invoice: Any) -> Optional[str]:
    """Return the newest card the customer agreed to be charged on; a commercial customer pays by EFT."""
    if is_commercial(invoice.customer, invoice.company):
        return None

    cards = authorizations.usable_authorizations(
        invoice.customer, invoice.company, has_recurring_consent=True
    )
    return cards[0].name if cards else None


def collect_invoice(invoice_name: str) -> Optional[str]:
    """
    Charge a subscription invoice to the customer's saved card.

    Returns the Payment Log raised, or None when the invoice is claimed or the
    customer has no chargeable card.
    """
    if has_open_collection(invoice_name):
        return None

    invoice = frappe.get_doc(SALES_INVOICE, invoice_name)
    card = collectable_card(invoice)
    if not card:
        return None

    return charge_saved_card(SALES_INVOICE, invoice_name, card)


def collection_queue() -> list:
    """Return every invoice due for collection, logging a lookup failure and answering with []."""
    try:
        return [invoice for company in auto_charge_companies() for invoice in collectable_invoices(company)]
    except Exception:
        frappe.log_error(
            title="Paystack subscription collection: lookup failed",
            message=frappe.get_traceback(),
        )
        return []


def collect_subscription_payments() -> None:
    """Queue the day's collection on the long queue: the scheduler's own queue stops a job after 300 s."""
    frappe.enqueue(
        run_collection,
        queue="long",
        timeout=COLLECTION_TIMEOUT,
        job_id="paystack_collection",
        deduplicate=True,
        now=frappe.flags.in_test,
    )


def run_collection() -> None:
    """
    Collect the outstanding subscription invoices of every opted-in company.

    Runs as Administrator. A declined card is recorded against its own invoice
    and the batch carries on.
    """
    session_user = frappe.session.user
    try:
        frappe.set_user("Administrator")  # nosemgrep - the scheduled collection needs a system user

        resolve_unanswered_charges(auto_charge_companies())

        for invoice in collection_queue():
            try:
                collect_invoice(invoice)
            except PaymentInProgress:
                continue
            except Exception:
                log_error_for(
                    title=f"Paystack subscription collection failed: {invoice}",
                    message=frappe.get_traceback(),
                    reference_doctype=SALES_INVOICE,
                    reference_name=invoice,
                )

        # Imported here because overdue_collection builds on this module.
        from frappe_paystack.utils.overdue_collection import collect_overdue_payments

        collect_overdue_payments()

        # After the charges, so a card that was declined today is reminded about today (spec 008).
        from frappe_paystack.utils.payment_reminders import send_payment_reminders

        failed = send_payment_reminders()
    finally:
        frappe.set_user(session_user)  # nosemgrep - restores the caller the job started as
    # After everything ran, so the Scheduled Job Log shows Failed while no customer waits on it (spec 012).
    if failed:
        frappe.db.commit()  # nosemgrep - keeps the Error Logs through the scheduler's rollback
        frappe.throw(_("Payment reminders failed for: {0}").format(", ".join(failed)))
