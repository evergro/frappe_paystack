"""The management cards and charts of the Paystack Dashboard (spec 009).

Rows are written straight to the database, so each query sees exactly the columns it reads, and the
test rolls them back. The test site holds a copy of real data, so every check counts a difference.
"""

import json
from unittest.mock import patch

import frappe
from frappe.desk.doctype.dashboard_chart.dashboard_chart import (
    get_group_by_chart_config,
)
from frappe.desk.doctype.number_card.number_card import get_result
from frappe.desk.doctype.tag.tag import add_tag
from frappe.utils import (
    add_days,
    get_first_day,
    getdate,
    now_datetime,
    nowdate,
    random_string,
)

from frappe_paystack import dashboard_widgets as widgets
from frappe_paystack.setup import create_dashboard_widgets
from frappe_paystack.tests.test_base import BaseTestCase
from frappe_paystack.utils import dashboard

PAYMENT_LOG = "Paystack Payment Log"
AUTHORIZATION = "Paystack Customer Authorization"
COMPANY = "_Test Company"
CUSTOMER_GROUP = "_Test Customer Group"


def insert(doctype: str, **values) -> str:
    """Write one row as given, without validation, and return its name."""
    doc = frappe.get_doc({"doctype": doctype, "name": f"_dash-{random_string(10)}", **values})
    doc.db_insert()
    return doc.name


def insert_log(status: str = "Completed", amount: float = 100, **values) -> str:
    return insert(
        PAYMENT_LOG,
        company=COMPANY,
        linked_doctype=values.pop("linked_doctype", "Sales Invoice"),
        linked_docname="x",
        amount=amount,
        amount_paid=amount,
        status=status,
        payment_date=values.pop("payment_date", nowdate()),
        **values,
    )


def insert_customer(**values) -> str:
    return insert(
        "Customer",
        customer_name=f"Dash {random_string(6)}",
        customer_group=CUSTOMER_GROUP,
        territory="_Test Territory",
        **values,
    )


def insert_user(roles: tuple = (), **values) -> str:
    email = f"dash-{random_string(8)}@example.com".lower()
    user = frappe.get_doc(
        {
            "doctype": "User",
            "name": email,
            "email": email,
            "first_name": "Dash",
            "enabled": 1,
            **values,
        }
    )
    user.db_insert()
    for role in roles:
        insert("Has Role", parent=email, parenttype="User", parentfield="roles", role=role)
    return email


def chart_total(chart: dict, dataset: int = 0) -> list:
    return chart["datasets"][dataset]["values"]


def count_group_by_chart(chart, filters: list) -> int:
    """Return how many rows the Group By chart counts, as Desk draws it."""
    config = get_group_by_chart_config(chart, filters)
    return sum(config["datasets"][0]["values"]) if config else 0


class DashboardTestCase(BaseTestCase):
    def tearDown(self) -> None:
        frappe.set_user("Administrator")
        frappe.db.rollback()
        frappe.clear_cache()


class TestRoles(DashboardTestCase):
    def test_a_user_without_a_dashboard_role_is_refused(self):
        frappe.set_user(insert_user())
        with self.assertRaises(frappe.PermissionError):
            dashboard.get_collected_by_method_chart()

    def test_an_accounts_manager_may_read(self):
        frappe.set_user(insert_user(roles=("Accounts Manager",)))
        chart = dashboard.get_collected_by_method_chart()
        self.assertEqual(len(chart["labels"]), 3)

    def test_every_custom_method_checks_the_role(self):
        frappe.set_user(insert_user())
        methods = [card["method"] for card in widgets.get_management_cards() if card.get("type") == "Custom"]
        for method in methods:
            with self.subTest(method=method), self.assertRaises(frappe.PermissionError):
                frappe.get_attr(method)()

    def test_the_workspace_and_charts_are_for_the_dashboard_roles(self):
        workspace = frappe.get_doc("Workspace", widgets.WORKSPACE)
        self.assertEqual({row.role for row in workspace.roles}, set(dashboard.DASHBOARD_ROLES))
        for chart in widgets.MANAGEMENT_CHARTS:
            roles = frappe.get_all("Has Role", {"parent": chart["chart_name"]}, pluck="role")
            self.assertEqual(set(roles), set(dashboard.DASHBOARD_ROLES))


class TestCollected(DashboardTestCase):
    def test_how_a_payment_was_made(self):
        row = frappe._dict
        self.assertEqual(dashboard.get_payment_method(row(customer_authorization="C1")), "Saved card")
        self.assertEqual(
            dashboard.get_payment_method(row(customer_authorization=None, linked_doctype="Customer")),
            "Card check",
        )
        for doctype in ("Sales Invoice", "Sales Order", "Dunning"):
            self.assertEqual(
                dashboard.get_payment_method(row(customer_authorization=None, linked_doctype=doctype)),
                "Payment link",
            )

    def test_captured_logs_land_in_their_method_and_period(self):
        before = dashboard.get_collected_by_method("today")
        insert_log(amount=300, customer_authorization="card")
        insert_log(amount=200)
        insert_log(amount=50, linked_doctype="Dunning", status="Partially Refunded")
        insert_log(amount=3, linked_doctype="Customer")
        insert_log(amount=999, status="Pending")
        insert_log(amount=999, status="Failed")
        insert_log(amount=999, payment_date=add_days(get_first_day(nowdate()), -1))
        after = dashboard.get_collected_by_method("today")

        self.assertEqual(after["Saved card"] - before["Saved card"], 300)
        self.assertEqual(after["Payment link"] - before["Payment link"], 250)
        self.assertEqual(after["Card check"] - before["Card check"], 3)

    def test_the_collected_cards_sum_todays_captures(self):
        create_dashboard_widgets()
        card = frappe.get_doc("Number Card", "Paystack Collected Today")
        before = get_result(card.as_dict(), card.filters_json)
        insert_log(amount=120)
        insert_log(amount=999, status="Pending")
        self.assertEqual(get_result(card.as_dict(), card.filters_json) - before, 120)

    def test_the_awaiting_payout_card_skips_paid_out_and_refunded_logs(self):
        card = frappe.get_doc("Number Card", "Paystack Awaiting Payout")
        before = get_result(card.as_dict(), card.filters_json)
        insert_log(amount=70)
        insert_log(amount=999, settlement="SETTLED")
        insert_log(amount=999, status="Refunded")
        self.assertEqual(get_result(card.as_dict(), card.filters_json) - before, 70)


class TestOwed(DashboardTestCase):
    def insert_invoice(self, days_overdue: int, outstanding: float, **values) -> str:
        return insert(
            "Sales Invoice",
            company=COMPANY,
            customer="_Test Customer",
            docstatus=values.pop("docstatus", 1),
            is_return=values.pop("is_return", 0),
            posting_date=add_days(self.today, -days_overdue - 30),
            due_date=add_days(self.today, -days_overdue),
            outstanding_amount=outstanding,
            **values,
        )

    def setUp(self) -> None:
        self.today = getdate("2026-06-15")

    def test_age_buckets(self):
        self.assertIsNone(dashboard.get_age_bucket(0))
        self.assertEqual(dashboard.get_age_bucket(1), "0–30 days")
        self.assertEqual(dashboard.get_age_bucket(30), "0–30 days")
        self.assertEqual(dashboard.get_age_bucket(31), "31–60 days")
        self.assertEqual(dashboard.get_age_bucket(60), "31–60 days")
        self.assertEqual(dashboard.get_age_bucket(61), "61+ days")

    def test_overdue_invoices_are_bucketed_by_age(self):
        before = dashboard.get_overdue_by_age(self.today)
        self.insert_invoice(10, 100)
        self.insert_invoice(45, 200)
        self.insert_invoice(90, 400)
        self.insert_invoice(-5, 999)
        self.insert_invoice(0, 999)
        self.insert_invoice(10, 0)
        self.insert_invoice(10, 999, docstatus=0)
        self.insert_invoice(10, 999, is_return=1)
        after = dashboard.get_overdue_by_age(self.today)

        self.assertEqual(after["0–30 days"] - before["0–30 days"], 100)
        self.assertEqual(after["31–60 days"] - before["31–60 days"], 200)
        self.assertEqual(after["61+ days"] - before["61+ days"], 400)


class TestCards(DashboardTestCase):
    def insert_card(self, customer: str = "_Test Customer", **values) -> str:
        card = {"active": 1, "reusable": 1, "recurring_consent": 1, "exp_month": "12"}
        card["exp_year"] = str(getdate(nowdate()).year + 2)
        card.update(values)
        return insert(AUTHORIZATION, customer=customer, company=COMPANY, channel="card", **card)

    def test_subscribers_split_by_auto_charge(self):
        charged, no_card, commercial, ended = (insert_customer() for _ in range(4))
        for customer in (charged, no_card, commercial):
            insert(
                "Subscription",
                party_type="Customer",
                party=customer,
                company=COMPANY,
                status="Active",
            )
        insert(
            "Subscription",
            party_type="Customer",
            party=ended,
            company=COMPANY,
            status="Cancelled",
        )
        for customer in (charged, commercial, ended):
            self.insert_card(customer=customer)

        with (
            patch.object(
                dashboard,
                "get_subscribers",
                return_value=self.subscribers(charged, no_card, commercial),
            ),
            patch.object(dashboard, "auto_charge_companies", return_value=[COMPANY]),
            patch(
                "frappe_paystack.utils.subscription.is_commercial",
                side_effect=lambda c, _co: c == commercial,
            ),
        ):
            split = dashboard.get_auto_charge_split()

        self.assertEqual(split, {"Yes": 1, "No": 2})

    def subscribers(self, *customers) -> set:
        """Only this test's customers: the real query is checked in test_ended_subscriptions_are_skipped."""
        return {(customer, COMPANY) for customer in customers}

    def test_ended_subscriptions_are_skipped(self):
        active, ended = insert_customer(), insert_customer()
        insert(
            "Subscription",
            party_type="Customer",
            party=active,
            company=COMPANY,
            status="Active",
        )
        insert(
            "Subscription",
            party_type="Customer",
            party=ended,
            company=COMPANY,
            status="Completed",
        )
        subscribers = dashboard.get_subscribers()
        self.assertIn((active, COMPANY), subscribers)
        self.assertNotIn((ended, COMPANY), subscribers)

    def test_nobody_is_on_auto_charge_when_the_company_does_not_auto_charge(self):
        customer = insert_customer()
        self.insert_card(customer=customer)
        with (
            patch.object(dashboard, "get_subscribers", return_value=self.subscribers(customer)),
            patch.object(dashboard, "auto_charge_companies", return_value=[]),
        ):
            split = dashboard.get_auto_charge_split()
        self.assertEqual(split, {"Yes": 0, "No": 1})


class TestReminders(DashboardTestCase):
    def insert_dunning(self, levels: tuple, status: str = "Unresolved", docstatus: int = 1, **values) -> str:
        name = insert(
            "Dunning",
            company=COMPANY,
            customer="_Test Customer",
            status=status,
            docstatus=docstatus,
            **values,
        )
        for level in levels:
            insert(
                "Overdue Payment",
                parent=name,
                parenttype="Dunning",
                parentfield="overdue_payments",
                dunning_level=level,
                docstatus=docstatus,
            )
        return name

    def test_the_service_paused_card_counts_tagged_customers(self):
        card = frappe.get_doc("Number Card", "Customers Service Paused")
        before = get_result(card.as_dict(), card.filters_json)
        add_tag("Service Paused", "Customer", insert_customer())
        add_tag("VIP", "Customer", insert_customer())
        self.assertEqual(get_result(card.as_dict(), card.filters_json) - before, 1)


class TestPortal(DashboardTestCase):
    def link_contact(self, customer: str, user: str | None) -> None:
        contact = insert("Contact", first_name="Dash", user=user)
        insert(
            "Dynamic Link",
            parent=contact,
            parenttype="Contact",
            parentfield="links",
            link_doctype="Customer",
            link_name=customer,
        )

    def test_customers_with_a_portal_login(self):
        before = dashboard.get_portal_customers()
        counted = insert_customer()
        self.link_contact(counted, insert_user(user_type="Website User"))
        self.link_contact(counted, insert_user(user_type="Website User"))
        disabled_user = insert_customer()
        self.link_contact(disabled_user, insert_user(user_type="Website User", enabled=0))
        staff = insert_customer()
        self.link_contact(staff, insert_user(user_type="System User"))
        no_user = insert_customer()
        self.link_contact(no_user, None)
        disabled_customer = insert_customer(disabled=1)
        self.link_contact(disabled_customer, insert_user(user_type="Website User"))

        self.assertEqual(dashboard.get_portal_customers() - before, {counted})

    def test_recent_logins(self):
        since = add_days(nowdate(), -30)
        before = dashboard.get_portal_customers(logged_in_since=since)
        recent, old, never = insert_customer(), insert_customer(), insert_customer()
        self.link_contact(
            recent,
            insert_user(user_type="Website User", last_login=add_days(now_datetime(), -10)),
        )
        self.link_contact(
            old,
            insert_user(user_type="Website User", last_login=add_days(now_datetime(), -40)),
        )
        self.link_contact(never, insert_user(user_type="Website User"))
        self.assertEqual(dashboard.get_portal_customers(logged_in_since=since) - before, {recent})

    def test_open_referrals_are_zero_without_the_portal(self):
        with patch.object(dashboard, "has_referrals", return_value=False):
            self.assertEqual(dashboard.count_open_referrals(), 0)


class TestReferralCard(DashboardTestCase):
    def blocks(self) -> list:
        return [
            block["id"]
            for block in json.loads(frappe.db.get_value("Workspace", widgets.WORKSPACE, "content"))
        ]

    def rows(self) -> list:
        return [row.number_card_name for row in frappe.get_doc("Workspace", widgets.WORKSPACE).number_cards]

    def test_the_card_follows_the_portal_doctype(self):
        create_dashboard_widgets()
        with patch.object(widgets, "has_referrals", return_value=False):
            widgets.sync_referral_card()
        self.assertNotIn(widgets.REFERRAL_CARD, self.rows())
        self.assertNotIn(widgets.REFERRAL_BLOCK["id"], self.blocks())

        with patch.object(widgets, "has_referrals", return_value=True):
            widgets.sync_referral_card()
            widgets.sync_referral_card()
        blocks = self.blocks()
        self.assertEqual(self.rows().count(widgets.REFERRAL_CARD), 1)
        self.assertEqual(
            blocks.index(widgets.REFERRAL_BLOCK["id"]),
            blocks.index(widgets.REFERRAL_AFTER_BLOCK) + 1,
        )

    def test_only_money_widgets_carry_a_currency(self):
        money = {"Paystack Collected by Method", "Overdue by Age"}
        cards = [card["name"] for card in widgets.get_management_cards() if card.get("type") == "Custom"]
        charts = [chart["chart_name"] for chart in widgets.MANAGEMENT_CHARTS]
        frappe.db.delete("Number Card", {"name": ["in", cards]})
        frappe.db.delete("Dashboard Chart", {"name": ["in", charts]})
        create_dashboard_widgets()
        widgets_by_doctype = {"Number Card": cards, "Dashboard Chart": charts}
        for doctype, names in widgets_by_doctype.items():
            for name in names:
                currency = frappe.db.get_value(doctype, name, "currency")
                with self.subTest(widget=name):
                    self.assertEqual(bool(currency), name in money)

    def test_every_workspace_card_and_chart_exists(self):
        create_dashboard_widgets()
        workspace = frappe.get_doc("Workspace", widgets.WORKSPACE)
        for row in workspace.number_cards:
            self.assertTrue(
                frappe.db.exists("Number Card", row.number_card_name),
                row.number_card_name,
            )
        for row in workspace.charts:
            self.assertTrue(frappe.db.exists("Dashboard Chart", row.chart_name), row.chart_name)
            source = frappe.db.get_value("Dashboard Chart", row.chart_name, "source")
            self.assertTrue(not source or frappe.db.exists("Dashboard Chart Source", source), source)


class TestCardsOpenTheirList(DashboardTestCase):
    """Each Document Type card and Group By chart equals the list its filters open (spec 061, item 8)."""

    def setUp(self) -> None:
        create_dashboard_widgets()

    def get_filters(self, card) -> list:
        """Return the card's filters as the browser sends them, with today's date for the JS expressions."""
        values = {
            "frappe.datetime.get_today()": nowdate(),
            'frappe.datetime.get_today().split("-")[0]': str(getdate(nowdate()).year),
        }
        dynamic = [[*row[:3], values[row[3]]] for row in json.loads(card.dynamic_filters_json or "[]")]
        return [*json.loads(card.filters_json or "[]"), *dynamic]

    def get_card_and_list(self, name: str) -> tuple[float, float]:
        """Return what the card shows, and the same figure worked out from the rows its list opens."""
        card = frappe.get_doc("Number Card", name)
        filters = self.get_filters(card)
        shown = get_result(card.as_dict(), filters)
        rows = frappe.get_list(
            card.document_type,
            filters=filters,
            fields=["*"],
            limit_page_length=0,
            order_by=None,
        )
        if card.function == "Sum":
            return shown, sum(row[card.aggregate_function_based_on] or 0 for row in rows)
        return shown, len(rows)

    def insert_invoice(self, due_in_days: int, outstanding: float) -> str:
        return insert(
            "Sales Invoice",
            company=COMPANY,
            customer="_Test Customer",
            docstatus=1,
            is_return=0,
            posting_date=add_days(nowdate(), -60),
            due_date=add_days(nowdate(), due_in_days),
            outstanding_amount=outstanding,
        )

    def test_overdue_invoices(self):
        before, _list = self.get_card_and_list("Invoices Overdue")
        self.insert_invoice(-5, 100)
        self.insert_invoice(0, 999)
        self.insert_invoice(5, 999)
        self.insert_invoice(-5, 0)
        shown, listed = self.get_card_and_list("Invoices Overdue")
        self.assertEqual(shown, listed)
        self.assertEqual(shown - before, 100)

    def test_consented_cards(self):
        year = getdate(nowdate()).year
        before, _list = self.get_card_and_list("Paystack Consented Cards")
        values = {
            "active": 1,
            "reusable": 1,
            "recurring_consent": 1,
            "exp_month": "12",
            "exp_year": str(year + 2),
        }
        for override in (
            {},
            {"recurring_consent": 0},
            {"active": 0},
            {"reusable": 0},
            {"exp_year": str(year - 1)},
        ):
            insert(
                AUTHORIZATION,
                customer="_Test Customer",
                company=COMPANY,
                channel="card",
                **{**values, **override},
            )
        shown, listed = self.get_card_and_list("Paystack Consented Cards")
        self.assertEqual(shown, listed)
        self.assertEqual(shown - before, 1)

    def test_late_fees_collected(self):
        before, _list = self.get_card_and_list("Late Fees Collected")
        for status, fee, docstatus in (
            ("Resolved", 80, 1),
            ("Unresolved", 999, 1),
            ("Resolved", 999, 0),
        ):
            insert(
                "Dunning",
                company=COMPANY,
                customer="_Test Customer",
                status=status,
                dunning_fee=fee,
                docstatus=docstatus,
            )
        shown, listed = self.get_card_and_list("Late Fees Collected")
        self.assertEqual(shown, listed)
        self.assertEqual(shown - before, 80)

    def test_card_names_are_those_the_list_opens(self):
        customer = insert_customer()
        user = insert_user(user_type="Website User")
        contact = insert("Contact", first_name="Dash", user=user)
        insert(
            "Dynamic Link",
            parent=contact,
            parenttype="Contact",
            parentfield="links",
            link_doctype="Customer",
            link_name=customer,
        )
        route_options = dashboard.make_portal_card(dashboard.get_portal_customers())
        listed = frappe.get_list(
            "Customer",
            filters=route_options["route_options"],
            pluck="name",
            order_by=None,
        )
        self.assertEqual(route_options["value"], len(listed))
        self.assertIn(customer, listed)

    def test_open_dunnings_chart(self):

        chart = frappe.get_doc("Dashboard Chart", "Open Dunnings by Level")
        filters = json.loads(chart.filters_json)
        before = count_group_by_chart(chart, filters)
        for status, docstatus in (
            ("Unresolved", 1),
            ("Resolved", 1),
            ("Unresolved", 0),
        ):
            insert(
                "Dunning",
                company=COMPANY,
                customer="_Test Customer",
                status=status,
                docstatus=docstatus,
            )
        shown = count_group_by_chart(chart, filters)
        listed = frappe.get_list("Dunning", filters=filters, limit_page_length=0, pluck="name", order_by=None)
        self.assertEqual(shown, len(listed))
        self.assertEqual(shown - before, 1)

    def test_payment_links_chart(self):

        chart = frappe.get_doc("Dashboard Chart", "Payment Links Sent vs Paid")
        filters = json.loads(chart.filters_json)
        for gateway, status, docstatus in (
            ("Paystack", "Paid", 1),
            ("Paystack", "Requested", 1),
            ("Stripe", "Paid", 1),
        ):
            insert(
                "Payment Request",
                payment_gateway=gateway,
                status=status,
                docstatus=docstatus,
            )
        shown = count_group_by_chart(chart, filters)
        listed = frappe.get_list(
            "Payment Request",
            filters=filters,
            limit_page_length=0,
            pluck="name",
            order_by=None,
        )
        self.assertEqual(shown, len(listed))

    def test_updating_an_existing_card_changes_it(self):
        frappe.db.set_value(
            "Number Card",
            "Invoices Overdue",
            {"type": "Custom", "method": "x", "filters_json": "[]"},
        )
        create_dashboard_widgets()
        card = frappe.get_doc("Number Card", "Invoices Overdue")
        self.assertEqual((card.type, card.method), ("Document Type", ""))
        self.assertIn("due_date", card.dynamic_filters_json)
