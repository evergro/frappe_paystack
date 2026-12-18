"""Service pauses after 14 days overdue, shown as a Customer tag (spec 008 phase 3)."""

from unittest.mock import patch

import frappe
from frappe.utils import add_days, getdate, nowdate

from frappe_paystack.tests.factories import TEST_CUSTOMER
from frappe_paystack.tests.test_payment_reminders import ReminderTestCase
from frappe_paystack.utils import service_pause as pause

PAUSE_COMMENT = "Service paused"


class TestServicePause(ReminderTestCase):
    def setUp(self) -> None:
        super().setUp()
        # The shared test customer carries other overdue invoices from earlier runs, so only this
        # test's own invoice decides who is overdue.
        patcher = patch.object(pause, "get_overdue_customers", self.get_own_overdue_customers)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.clear_tag)
        self.clear_tag()
        # Comments from earlier runs stay on the shared test customer.
        self.before = {
            text: self.comments(text) for text in (PAUSE_COMMENT, "Service resumed")
        }

    def get_own_overdue_customers(self, company: str, days: int) -> set[str]:
        invoice = frappe.db.get_value(
            "Sales Invoice", self.invoice, ["due_date", "outstanding_amount"], as_dict=True
        )
        is_overdue = invoice.outstanding_amount > 0 and getdate(invoice.due_date) <= getdate(
            add_days(nowdate(), -days)
        )
        return {TEST_CUSTOMER} if is_overdue else set()

    def clear_tag(self) -> None:
        if pause.is_service_paused(TEST_CUSTOMER):
            pause.remove_tag(pause.SERVICE_PAUSED_TAG, "Customer", TEST_CUSTOMER)

    def comments(self, text: str) -> int:
        return frappe.db.count(
            "Comment",
            {
                "reference_doctype": "Customer",
                "reference_name": TEST_CUSTOMER,
                "content": ["like", f"{text}%"],
            },
        )

    def test_a_customer_fourteen_days_overdue_is_paused(self):
        self.make_overdue(14)
        pause.update_service_pauses()

        self.assertTrue(pause.is_service_paused(TEST_CUSTOMER))
        self.assertEqual(self.comments(PAUSE_COMMENT) - self.before[PAUSE_COMMENT], 1)

    def test_a_customer_under_fourteen_days_is_left_alone(self):
        self.make_overdue(13)
        pause.update_service_pauses()

        self.assertFalse(pause.is_service_paused(TEST_CUSTOMER))

    def test_a_second_run_changes_nothing(self):
        self.make_overdue(20)
        pause.update_service_pauses()
        pause.update_service_pauses()

        self.assertEqual(self.comments(PAUSE_COMMENT) - self.before[PAUSE_COMMENT], 1)

    def test_paying_resumes_the_service(self):
        self.make_overdue(14)
        pause.update_service_pauses()
        frappe.db.set_value(
            "Sales Invoice", self.invoice, {"outstanding_amount": 0, "status": "Paid"}
        )
        pause.update_service_pauses()

        self.assertFalse(pause.is_service_paused(TEST_CUSTOMER))
        self.assertEqual(
            self.comments("Service resumed") - self.before["Service resumed"], 1
        )

    def test_the_days_are_a_setting_and_zero_never_pauses(self):
        self.make_overdue(14)
        self.set_setting("service_pause_days", 45)
        pause.update_service_pauses()
        self.assertFalse(pause.is_service_paused(TEST_CUSTOMER))

        self.set_setting("service_pause_days", 0)
        self.assertIsNone(pause.get_customers_to_pause())

    def test_a_customer_who_switched_reminders_off_is_still_paused(self):
        from portal.services.notifications import save_settings

        save_settings(TEST_CUSTOMER, "email", {"invoices": False})
        self.addCleanup(
            frappe.db.delete,
            "Customer Notification Setting",
            {"customer": TEST_CUSTOMER},
        )
        self.make_overdue(14)
        pause.update_service_pauses()

        self.assertTrue(pause.is_service_paused(TEST_CUSTOMER))

    def test_the_daily_job_updates_the_pauses(self):
        from frappe_paystack.utils.payment_reminders import send_payment_reminders

        self.make_overdue(14)
        # Only the pause is under test: the site's other overdue invoices must not be reminded.
        with patch("frappe_paystack.utils.payment_reminders.remind_with_savepoint"):
            send_payment_reminders()

        self.assertTrue(pause.is_service_paused(TEST_CUSTOMER))


class TestDailyRun(ReminderTestCase):
    def test_the_noon_collection_runs_the_reminders_after_the_charges(self):
        from frappe_paystack.utils.subscription import collect_subscription_payments

        calls = []
        with (
            patch(
                "frappe_paystack.utils.subscription.collection_queue", return_value=[]
            ),
            patch(
                "frappe_paystack.utils.overdue_collection.collect_overdue_payments",
                side_effect=lambda: calls.append("charge"),
            ),
            patch(
                "frappe_paystack.utils.payment_reminders.send_payment_reminders",
                side_effect=lambda: calls.append("remind"),
            ),
        ):
            collect_subscription_payments()

        self.assertEqual(calls, ["charge", "remind"])
