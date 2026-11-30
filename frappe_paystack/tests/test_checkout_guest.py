"""A guest opening a subscription invoice's pay link can see the checkout."""

from unittest.mock import patch

import frappe
from erpnext.accounts.doctype.subscription_plan import subscription_plan

from frappe_paystack.tests.factories import (
    TEST_COMPANY,
    TEST_CUSTOMER,
    TEST_ITEM,
    ItemFactory,
    cleanup_doc,
)
from frappe_paystack.tests.test_base import PaystackTestCase
from frappe_paystack.utils.checkout import recurring_amount

PLAN = "_Test Paystack Guest Checkout Plan"

original_get_plan_rate = subscription_plan.get_plan_rate


def get_plan_rate_with_read_check(plan, *args, **kwargs):
    """Newer ERPNext v15 checks read permission on the plan, as production does."""
    frappe.get_doc("Subscription Plan", plan).check_permission("read")
    return original_get_plan_rate(plan, *args, **kwargs)


class TestGuestCheckout(PaystackTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.plan = self.create_plan()
        self.subscription = frappe._dict(
            party=TEST_CUSTOMER,
            current_invoice_start=None,
            current_invoice_end=None,
            additional_discount_percentage=0,
            additional_discount_amount=0,
            plans=[frappe._dict(plan=self.plan, qty=1)],
        )
        self.addCleanup(frappe.set_user, frappe.session.user)

    def create_plan(self) -> str:
        """A Fixed Rate plan of R1,400, filling the visit count another app may require."""
        ItemFactory.create(item_code=TEST_ITEM)
        plan = frappe.get_doc(
            {
                "doctype": "Subscription Plan",
                "plan_name": PLAN,
                "item": TEST_ITEM,
                "price_determination": "Fixed Rate",
                "cost": 1400,
                "currency": frappe.db.get_value(
                    "Company", TEST_COMPANY, "default_currency"
                ),
                "billing_interval": "Month",
                "billing_interval_count": 1,
            }
        )
        if plan.meta.has_field("custom_visits_per_month"):
            plan.custom_visits_per_month = 4
        plan.insert(ignore_permissions=True)
        self.addCleanup(cleanup_doc, "Subscription Plan", plan.name)
        return plan.name

    @patch.object(subscription_plan, "get_plan_rate", get_plan_rate_with_read_check)
    def test_guest_sees_the_monthly_amount(self):
        """A customer paying by emailed link is a guest, who may not read Subscription Plan."""
        frappe.set_user("Guest")

        self.assertEqual(recurring_amount(self.subscription), 1400)
        self.assertEqual(frappe.session.user, "Guest")
