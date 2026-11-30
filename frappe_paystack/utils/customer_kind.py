"""Which customers pay by EFT, from the Commercial Customer Groups on the gateway setting."""

import frappe
from frappe.utils.nestedset import get_descendants_of

GATEWAY_DOCTYPE = "Paystack Gateway Setting"
CUSTOMER_GROUP = "Customer Group"


def commercial_groups(company: str) -> set:
    """Return the groups the company's enabled gateway marks commercial, with every group below them."""
    setting = frappe.db.get_value(GATEWAY_DOCTYPE, {"enabled": 1, "company": company})
    if not setting:
        return set()

    listed = frappe.get_all(
        "Paystack Customer Group",
        filters={"parent": setting, "parenttype": GATEWAY_DOCTYPE},
        pluck="customer_group",
    )
    groups = set(listed)
    for group in listed:
        groups.update(get_descendants_of(CUSTOMER_GROUP, group, ignore_permissions=True))
    return groups


def is_commercial(customer: str | None, company: str) -> bool:
    """Report whether the customer's group, as it is now, is one of the company's commercial groups."""
    if not customer:
        return False
    return frappe.db.get_value("Customer", customer, "customer_group") in commercial_groups(company)
