"""
Checkout links backed by ERPNext's Payment Request.

The webhook settles these with PaymentRequest.set_as_paid(), which books the
Payment Entry and raises the Sales Invoice that bills the order.
"""

from typing import Any

import frappe
from erpnext.accounts.doctype.payment_request.payment_request import (
    make_payment_request,
)
from frappe import _
from frappe.utils import flt

PAYMENT_GATEWAY = "Paystack"

# Doctypes ERPNext's Payment Request can bill.
BILLABLE_DOCTYPES = ("Sales Order", "Sales Invoice")

# A submitted request in one of these statuses is still collectable.
OPEN_REQUEST_STATUSES = ("Requested", "Initiated", "Partially Paid")


def can_bill_through_payment_request(doctype: str) -> bool:
    """Return whether a Payment Request can bill this doctype."""
    return doctype in BILLABLE_DOCTYPES


def resolve_payment_entry(payment_request: str) -> str | None:
    """
    Return the submitted Payment Entry ERPNext booked for a Payment Request.

    The reference row's payment_request is dropped when the allocation moves onto
    a raised Sales Invoice, leaving reference_no as the link.
    """
    return frappe.db.get_value(
        "Payment Entry Reference",
        {"payment_request": payment_request, "docstatus": 1},
        "parent",
    ) or frappe.db.get_value(
        "Payment Entry", {"reference_no": payment_request, "docstatus": 1}, "name"
    )


def gateway_account(company: str | None) -> str | None:
    """Return the Paystack Payment Gateway Account for a company."""
    if not company:
        return None

    return frappe.db.get_value(
        "Payment Gateway Account",
        {"payment_gateway": PAYMENT_GATEWAY, "company": company},
        "name",
    )


def open_payment_request(doc: Any, amount: float) -> str | None:
    """Return a submitted, unpaid Payment Request already billing this amount."""
    return frappe.db.get_value(
        "Payment Request",
        {
            "reference_doctype": doc.doctype,
            "reference_name": doc.name,
            "docstatus": 1,
            "status": ["in", OPEN_REQUEST_STATUSES],
            "grand_total": flt(amount),
        },
        "name",
    )


def ensure_request_mode(request: Any) -> None:
    """Give a Paystack request the gateway's mode of payment, which ERPNext copies onto its Payment Entry."""
    if request.mode_of_payment:
        return

    mode = frappe.db.get_value(
        "Paystack Gateway Setting", {"enabled": 1, "company": request.get("company")}, "mode_of_payment"
    )
    if mode:
        request.mode_of_payment = mode
        if not request.is_new():
            frappe.db.set_value("Payment Request", request.name, "mode_of_payment", mode, update_modified=False)


def build_payment_request(
    doc: Any,
    amount: float,
    email: str | None = None,
    send_email: bool = False,
    subject: str | None = None,
) -> Any:
    """
    Return a submitted Paystack Payment Request billing amount on doc.

    send_email lets ERPNext email its message, with the document's PDF, on submit.
    """
    args = {
        "dt": doc.doctype,
        "dn": doc.name,
        "party_type": "Customer",
        "party": doc.get("customer"),
        "recipient_id": email,
        "mute_email": not send_email,
        "return_doc": True,
    }
    account = gateway_account(doc.get("company"))
    if account:
        args["payment_gateway_account"] = account

    request = make_payment_request(**args)

    # get_payment_url() reads the gateway an account puts on the request.
    if not request.payment_gateway:
        frappe.throw(
            _(
                "No Payment Gateway Account is set up for {0}. "
                "Save the Paystack Gateway Setting to create one."
            ).format(doc.get("company"))
        )

    # make_payment_request bills the whole outstanding.
    if flt(amount) and flt(amount) < flt(request.grand_total):
        request.grand_total = flt(amount)

    # The Email channel books a Payment Entry when set_as_paid() runs.
    request.payment_channel = "Email"
    request.flags.mute_email = not send_email
    if subject:
        request.subject = subject

    # version-16 bills a paid Sales Order only when this is set.
    if request.reference_doctype == "Sales Order" and request.meta.has_field(
        "make_sales_invoice"
    ):
        request.make_sales_invoice = 1

    ensure_request_mode(request)

    # make_payment_request hands back an unsaved draft.
    if request.get("__unsaved"):
        request.insert(ignore_permissions=True)
    request.submit()

    return request


def payment_request_checkout_url(
    doc: Any, amount: float, email: str | None = None
) -> str:
    """
    Return a Paystack checkout URL backed by a submitted Payment Request.

    get_payment_url() raises the Paystack Payment Log and stores the request on it.
    """
    existing = open_payment_request(doc, amount)
    if existing:
        return frappe.get_doc("Payment Request", existing).get_payment_url()

    return build_payment_request(doc, amount, email).get_payment_url()
