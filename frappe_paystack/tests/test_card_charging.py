"""Every due invoice is charged, and none twice, even when a run dies or two overlap (spec 014)."""

import threading
import time
from unittest.mock import patch

import frappe
import requests
from frappe.utils import add_days, add_to_date, now_datetime, today

from frappe_paystack.api import make_payment_link
from frappe_paystack.tests.factories import TEST_COMPANY
from frappe_paystack.tests.test_subscription import SubscriptionTestCase
from frappe_paystack.utils import overdue_collection, subscription
from frappe_paystack.utils.attempts import start_attempt

PAYMENT_LOG = "Paystack Payment Log"
SALES_INVOICE = "Sales Invoice"


class Killed(BaseException):
    """The worker process dying: no `except Exception` sees it."""


class FakePaystack:
    """Takes charges, refuses a reference twice and answers verify, as Paystack does."""

    def __init__(self) -> None:
        self.transactions = {}
        self.requests = []
        self.behaviour = "success"

    @property
    def captures(self) -> int:
        return sum(1 for row in self.transactions.values() if row["status"] == "success")

    def charge(self, reference: str, amount: float, currency: str, metadata: dict, **kwargs) -> dict:
        self.requests.append(reference)
        if self.behaviour == "killed before Paystack":
            raise Killed
        if reference in self.transactions:
            frappe.throw("Duplicate Transaction Reference")
        status = "failed" if self.behaviour == "declined" else "success"
        self.transactions[reference] = {
            "id": f"tx-{reference}",
            "reference": reference,
            "status": status,
            "amount": round(amount * 100),
            "currency": currency,
            "metadata": metadata,
        }
        if self.behaviour == "killed":
            raise Killed
        if self.behaviour == "timeout":
            raise requests.Timeout("Paystack did not answer")
        return self.transactions[reference]

    def verify(self, company: str, reference: str) -> dict | None:
        return self.transactions.get(reference)


class ChargingTestCase(SubscriptionTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.paystack = FakePaystack()
        for target, replacement in (
            ("frappe_paystack.api.charge_authorization", self.paystack.charge),
            ("frappe_paystack.utils.attempts.paystack_transaction", self.paystack.verify),
            # Only this test's company, whatever the site holds
            ("frappe_paystack.utils.subscription.auto_charge_companies", lambda: [TEST_COMPANY]),
            ("frappe_paystack.utils.payment_reminders.send_payment_reminders", list),
            ("frappe_paystack.utils.overdue_collection.collect_overdue_payments", lambda: None),
        ):
            patcher = patch(target, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.saved_card()
        self.invoice = self.subscription_invoice()
        self.addCleanup(self.drop_logs)
        # The rest of the site's invoices are not this test's to charge
        queue = patch.object(subscription, "collection_queue", return_value=[self.invoice])
        self.queue = queue.start()
        self.addCleanup(queue.stop)
        frappe.db.commit()

    def drop_logs(self) -> None:
        frappe.db.delete(PAYMENT_LOG, {"linked_docname": self.invoice})
        frappe.db.commit()

    def run_job(self) -> None:
        subscription.collect_subscription_payments()

    def die_during_run(self) -> None:
        with self.assertRaises(Killed):
            self.run_job()
        # What a dead process had not committed is gone
        frappe.db.rollback()
        self.paystack.behaviour = "success"

    def logs(self) -> list:
        return frappe.get_all(
            PAYMENT_LOG,
            filters={"linked_docname": self.invoice},
            fields=["name", "status", "customer_authorization"],
            order_by="creation asc",
        )

    def a_day_passes(self) -> None:
        yesterday = add_to_date(now_datetime(), days=-1)
        for log in self.logs():
            frappe.db.set_value(PAYMENT_LOG, log.name, "modified", yesterday, update_modified=False)
        frappe.db.commit()


class TestNeverTwice(ChargingTestCase):
    def test_two_runs_in_a_row_charge_once(self):
        self.run_job()
        self.run_job()

        self.assertEqual(len(self.paystack.requests), 1)

    def test_two_runs_at_the_same_time_charge_once(self):
        both_have_checked = threading.Barrier(2, timeout=30)
        choose_card = subscription.collectable_card

        def wait_for_the_other_run(invoice):
            both_have_checked.wait()
            return choose_card(invoice)

        charge = self.paystack.charge

        def slow_charge(**kwargs):
            time.sleep(1)
            return charge(**kwargs)

        site, errors = frappe.local.site, []

        def run():
            frappe.init(site=site)
            frappe.connect()
            frappe.flags.in_test = True
            try:
                frappe.set_user("Administrator")
                subscription.collect_invoice(self.invoice)
                frappe.db.commit()
            except Exception as error:  # noqa: BLE001 - handed to the test thread
                errors.append(type(error).__name__)
            finally:
                frappe.destroy()

        with (
            patch.object(subscription, "collectable_card", wait_for_the_other_run),
            patch("frappe_paystack.api.charge_authorization", slow_charge),
        ):
            threads = [threading.Thread(target=run) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=90)
        frappe.db.commit()

        self.assertEqual(len(self.paystack.requests), 1, errors)
        self.assertLessEqual(set(errors), {"PaymentInProgress"})

    def test_a_run_killed_after_paystack_took_the_money_keeps_the_record(self):
        self.paystack.behaviour = "killed"
        self.die_during_run()

        self.assertEqual(len(self.logs()), 1)
        self.assertTrue(self.logs()[0].customer_authorization)
        self.run_job()
        self.assertEqual(len(self.paystack.requests), 1)

        self.a_day_passes()
        self.run_job()

        self.assertEqual(len(self.paystack.requests), 1)
        self.assertEqual(frappe.db.get_value(SALES_INVOICE, self.invoice, "outstanding_amount"), 0)

    def test_a_run_killed_before_paystack_heard_of_it_charges_later(self):
        self.paystack.behaviour = "killed before Paystack"
        self.die_during_run()
        self.run_job()
        self.assertEqual(self.paystack.captures, 0)

        self.a_day_passes()
        self.run_job()

        self.assertEqual(self.paystack.captures, 1)

    def test_a_timeout_after_paystack_took_the_money_is_booked_not_charged_again(self):
        self.paystack.behaviour = "timeout"
        self.run_job()
        self.paystack.behaviour = "success"
        self.run_job()

        self.a_day_passes()
        self.run_job()

        self.assertEqual(len(self.paystack.requests), 1)
        self.assertEqual(frappe.db.get_value(SALES_INVOICE, self.invoice, "outstanding_amount"), 0)

    def test_a_declined_card_is_tried_once_a_run_with_a_new_reference(self):
        self.paystack.behaviour = "declined"
        self.run_job()

        self.assertEqual([log.status for log in self.logs()], ["Failed"])
        self.run_job()

        self.assertEqual(len(self.paystack.requests), 2)
        self.assertEqual(len(set(self.paystack.requests)), 2)


class TestEveryInvoice(ChargingTestCase):
    def test_no_limit_leaves_a_newer_invoice_out(self):
        older = self.subscription_invoice()
        frappe.db.set_value(SALES_INVOICE, older, "due_date", add_days(today(), -30))

        # A limit of 1 stands for the run's old limit of 50
        with patch.object(subscription, "COLLECTION_LIMIT", 1, create=True):
            due = subscription.collectable_invoices(TEST_COMPANY)

        self.assertIn(older, due)
        self.assertIn(self.invoice, due)
        self.assertLess(due.index(older), due.index(self.invoice))

    def test_no_limit_leaves_an_overdue_document_out(self):
        invoices = [self.customer_invoice(), self.customer_invoice()]
        for days, name in zip((30, 3), invoices):
            frappe.db.set_value(SALES_INVOICE, name, "due_date", add_days(today(), -days))

        with patch.object(overdue_collection, "COLLECTION_LIMIT", 1, create=True):
            due = [name for _doctype, name in overdue_collection.get_overdue_documents(TEST_COMPANY)]

        self.assertLess(due.index(invoices[0]), due.index(invoices[1]))

    def test_the_run_is_queued_where_it_has_time(self):
        with patch.object(frappe, "enqueue") as enqueue:
            subscription.collect_subscription_payments()

        self.assertEqual(enqueue.call_args.kwargs["queue"], "long")
        self.assertGreaterEqual(enqueue.call_args.kwargs["timeout"], 3600)
        self.assertTrue(enqueue.call_args.kwargs["deduplicate"])


class TestPendingLinks(ChargingTestCase):
    def open_link(self) -> str:
        url = make_payment_link(frappe.get_doc(SALES_INVOICE, self.invoice))
        frappe.db.commit()
        return url.rsplit("/", 1)[-1]

    def test_an_unused_old_link_does_not_stop_the_card(self):
        self.open_link()
        self.a_day_passes()

        self.run_job()

        self.assertEqual(self.paystack.captures, 1)
        self.assertEqual(len(self.logs()), 1)

    def test_a_new_link_is_left_to_the_customer(self):
        self.open_link()

        self.run_job()

        self.assertEqual(self.paystack.requests, [])

    def test_an_old_link_being_paid_now_is_left_to_the_customer(self):
        link = self.open_link()
        self.a_day_passes()
        start_attempt(frappe.get_doc(PAYMENT_LOG, link))
        frappe.db.commit()

        self.run_job()

        self.assertEqual(self.paystack.requests, [])

    def test_an_abandoned_attempt_is_charged_under_a_new_reference(self):
        link = self.open_link()
        frappe.db.set_value(PAYMENT_LOG, link, "payment_reference", link)
        self.paystack.transactions[link] = {"status": "abandoned"}
        self.a_day_passes()

        self.run_job()

        self.assertEqual(self.paystack.requests, [f"{link}-2"])
