"""The checkout prices and words a subscription's later invoices the way the Subscription will bill them."""

from unittest.mock import patch

import frappe
from erpnext.accounts.doctype.subscription_plan import subscription_plan
from frappe.utils import flt, fmt_money, today

from frappe_paystack.tests.factories import (
    TEST_COMPANY,
    TEST_CUSTOMER,
    TEST_ITEM,
    ItemFactory,
    cleanup_doc,
)
from frappe_paystack.tests.test_base import PaystackTestCase
from frappe_paystack.utils.checkout import recurring_amount, subscription_terms

MONTHLY_PLAN = "_Test Paystack Guest Checkout Plan"
YEARLY_PLAN = "_Test Paystack Yearly Checkout Plan"
# A whole year after the discount, so the site's rounding of the total does not matter.
MONTH_PRICE = 1705
YEAR_DISCOUNT_PERCENT = 10
THIS_MODULE = "frappe_paystack.tests.test_checkout_guest"

original_get_plan_rate = subscription_plan.get_plan_rate


def get_plan_rate_with_read_check(plan, *args, **kwargs):
    """Newer ERPNext v15 checks read permission on the plan, as production does."""
    frappe.get_doc("Subscription Plan", plan).check_permission("read")
    return original_get_plan_rate(plan, *args, **kwargs)


def bill_twelve_months(subscription, plans, prorate=0):
    """What another app's Subscription override does: a yearly row holds a month, the invoice bills twelve."""
    return [{"item_code": TEST_ITEM, "qty": flt(row.qty) * 12, "rate": MONTH_PRICE} for row in plans]


def take_the_year_discount(invoice, method=None):
    """What another app's Sales Invoice before_validate hook does: the discount for paying a year ahead."""
    total = sum(flt(item.qty) * flt(item.rate) for item in invoice.items)
    invoice.discount_amount = flt(total * YEAR_DISCOUNT_PERCENT / 100, 2)
    invoice.apply_discount_on = "Grand Total"


YEAR_HOOKS = {"Sales Invoice": {"before_validate": [f"{THIS_MODULE}.take_the_year_discount"]}}


class TestGuestCheckout(PaystackTestCase):
    def setUp(self) -> None:
        super().setUp()
        ItemFactory.create(item_code=TEST_ITEM)
        self.currency = frappe.db.get_value("Company", TEST_COMPANY, "default_currency")
        self.addCleanup(frappe.set_user, frappe.session.user)

    def create_plan(self, name: str, interval: str, cost: float) -> str:
        """A Fixed Rate plan, filling the visit count another app may require."""
        plan = frappe.get_doc(
            {
                "doctype": "Subscription Plan",
                "plan_name": name,
                "item": TEST_ITEM,
                "price_determination": "Fixed Rate",
                "cost": cost,
                "currency": self.currency,
                "billing_interval": interval,
                "billing_interval_count": 1,
            }
        )
        if plan.meta.has_field("custom_visits_per_month"):
            plan.custom_visits_per_month = 4
        plan.insert(ignore_permissions=True)
        self.addCleanup(cleanup_doc, "Subscription Plan", plan.name)
        return plan.name

    def subscription(self, plan: str):
        """An unsaved Subscription in its first period, of the class the site's apps give it."""
        subscription = frappe.new_doc("Subscription")
        subscription.update({"party_type": "Customer", "party": TEST_CUSTOMER, "company": TEST_COMPANY})
        subscription.update({"start_date": today(), "submit_invoice": 0})
        subscription.append("plans", {"plan": plan, "qty": 1})
        subscription.update_subscription_period(today())
        return subscription

    def order(self, amount: float):
        return frappe._dict(
            company=TEST_COMPANY, currency=self.currency, outstanding_amount=amount, grand_total=amount
        )

    @patch.object(subscription_plan, "get_plan_rate", get_plan_rate_with_read_check)
    def test_guest_sees_the_monthly_amount(self):
        """A customer paying by emailed link is a guest, who may not read Subscription Plan."""
        subscription = self.subscription(self.create_plan(MONTHLY_PLAN, "Month", 1400))
        frappe.set_user("Guest")

        self.assertEqual(recurring_amount(subscription), 1400)
        self.assertEqual(frappe.session.user, "Guest")

    def test_a_monthly_plan_is_worded_as_before(self):
        subscription = self.subscription(self.create_plan(MONTHLY_PLAN, "Month", 1400))

        terms = subscription_terms(subscription, self.order(1400))

        self.assertEqual(terms["plan_badge_text"], "Monthly subscription")
        self.assertEqual(terms["recurring_label"], "Monthly")
        self.assertEqual(terms["save_card_reason_text"], "Required so your monthly payment can be taken.")
        self.assertEqual(terms["period_text"], "a month")
        monthly = fmt_money(1400, currency=self.currency)
        self.assertIn(f"then {monthly} a month until you cancel", terms["consent_text"])

    @patch("frappe.get_doc_hooks", return_value=YEAR_HOOKS)
    def test_a_yearly_plan_promises_what_the_subscription_bills_for_a_year(self, _hooks):
        subscription = self.subscription(self.create_plan(YEARLY_PLAN, "Year", MONTH_PRICE))
        year = flt(12 * MONTH_PRICE * (100 - YEAR_DISCOUNT_PERCENT) / 100, 2)

        with patch.object(type(subscription), "get_items_from_plans", bill_twelve_months):
            terms = subscription_terms(subscription, self.order(year))

        self.assertEqual(terms["recurring_amount"], year)
        self.assertEqual(terms["plan_badge_text"], "Yearly subscription")
        self.assertEqual(terms["recurring_label"], "Yearly")
        self.assertEqual(terms["save_card_reason_text"], "Required so your yearly payment can be taken.")
        self.assertEqual(terms["period_text"], "a year")
        yearly = fmt_money(year, currency=self.currency)
        self.assertIn(f"then {yearly} a year until you cancel", terms["consent_text"])
