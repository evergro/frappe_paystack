"""Payment Request emails for submitted invoices and orders (spec 001)."""

from unittest.mock import patch

import frappe

from frappe_paystack.setup import (
    ERPNEXT_DEFAULT_MESSAGE,
    RECEIPT_CONDITION,
    RECEIPT_FLAG_CLAUSE,
    RECEIPT_NOTIFICATION,
    default_payment_request_message,
    ensure_message_fields_keep_jinja,
    ensure_message_is_code_editor,
    ensure_payment_request_message,
    ensure_receipt_notification,
    ensure_receipt_obeys_notification_settings,
)
from frappe_paystack.tests.factories import (
    TEST_COMPANY,
    TEST_CUSTOMER,
    CustomerAuthorizationFactory,
    GatewaySettingFactory,
    SalesInvoiceFactory,
    SalesOrderFactory,
)
from frappe_paystack.tests.test_base import PaystackTestCase
from frappe_paystack.utils.customer_emails import (
    SKIP_EMAIL_FLAG,
    is_payment_request_email_due,
    queue_payment_request_email,
    send_payment_request_email,
)
from frappe_paystack.utils.email_text import paystack_date
from frappe_paystack.utils.payment_request import gateway_account

from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

CUSTOMER_EMAIL = "invoice.customer@example.com"
AUTO_CHARGE_COMPANIES = "frappe_paystack.utils.subscription.auto_charge_companies"
# ERPNext queues its payment email through this name.
ERPNEXT_ENQUEUE = "erpnext.accounts.doctype.payment_request.payment_request.enqueue"


class CustomerEmailTestCase(PaystackTestCase):
    """A gateway with both emails switched on, the default message, and a customer with an email."""

    # The checkout commits its Payment Log, so it outlives the test's rollback.
    transient_doctypes = [  # noqa: RUF012 - extends the base class list
        *PaystackTestCase.transient_doctypes,
        "Paystack Payment Log",
    ]

    def setUp(self) -> None:
        super().setUp()
        self.gateway = GatewaySettingFactory.create()
        self.addCleanup(GatewaySettingFactory.cleanup, self.gateway)
        self.switch(invoice=1, order=1)
        self.set_account_message(default_payment_request_message())

        self.previous_email = frappe.db.get_value("Customer", TEST_CUSTOMER, "email_id")
        frappe.db.set_value("Customer", TEST_CUSTOMER, "email_id", CUSTOMER_EMAIL)
        self.addCleanup(
            frappe.db.set_value,
            "Customer",
            TEST_CUSTOMER,
            "email_id",
            self.previous_email,
        )

        # Submitting enqueues our job and ERPNext's mail; the tests run ours by hand.
        enqueue = patch("frappe.enqueue")
        self.enqueue = enqueue.start()
        self.addCleanup(enqueue.stop)
        erpnext_enqueue = patch(ERPNEXT_ENQUEUE)
        self.erpnext_enqueue = erpnext_enqueue.start()
        self.addCleanup(erpnext_enqueue.stop)

        self.invoice = SalesInvoiceFactory.create(rate=1000)
        self.addCleanup(SalesInvoiceFactory.cleanup, self.invoice)
        self.order = SalesOrderFactory.create(rate=800)
        self.addCleanup(SalesOrderFactory.cleanup, self.order)

    def switch(self, invoice: int, order: int) -> None:
        frappe.db.set_value(
            "Paystack Gateway Setting",
            self.gateway,
            {
                "email_sales_invoice_payment_request": invoice,
                "email_sales_order_payment_request": order,
            },
        )

    def set_account_message(self, message: str | None) -> None:
        account = gateway_account(TEST_COMPANY)
        previous = frappe.db.get_value("Payment Gateway Account", account, "message")
        self.addCleanup(
            frappe.db.set_value, "Payment Gateway Account", account, "message", previous
        )
        frappe.db.set_value("Payment Gateway Account", account, "message", message)

    def requests_for(self, doctype: str, name: str) -> list:
        return frappe.get_all(
            "Payment Request",
            filters={
                "reference_doctype": doctype,
                "reference_name": name,
                "docstatus": 1,
            },
            fields=["name", "subject", "email_to", "mute_email", "payment_url"],
        )

    def sent_emails(self) -> list:
        """The keyword arguments of each payment email ERPNext queued."""
        return [
            c.kwargs
            for c in self.erpnext_enqueue.call_args_list
            if c.kwargs.get("subject")
        ]


class TestPaymentRequestEmail(CustomerEmailTestCase):
    def test_submit_queues_the_request_after_commit(self):
        for doctype, name in (
            ("Sales Invoice", self.invoice),
            ("Sales Order", self.order),
        ):
            calls = [
                c
                for c in self.enqueue.call_args_list
                if c.kwargs.get("doctype") == doctype and c.kwargs.get("name") == name
            ]
            self.assertEqual(len(calls), 1, doctype)
            self.assertTrue(calls[0].kwargs["enqueue_after_commit"])

    def test_invoice_request_is_emailed_with_our_subject(self):
        send_payment_request_email("Sales Invoice", self.invoice)

        [request] = self.requests_for("Sales Invoice", self.invoice)
        self.assertEqual(
            request.subject, f"Evergro Landscapers: Invoice {self.invoice} for your yard"
        )
        self.assertEqual(request.email_to, CUSTOMER_EMAIL)
        self.assertFalse(request.mute_email)
        self.assertIn("/paystack-checkout/", request.payment_url)

    def test_erpnext_sends_the_message_with_the_pdf(self):
        """ERPNext renders the gateway account message and attaches the document's print."""
        send_payment_request_email("Sales Order", self.order)

        [email] = self.sent_emails()
        self.assertEqual(email["recipients"], CUSTOMER_EMAIL)
        self.assertEqual(
            email["subject"], f"Evergro Landscapers: Order {self.order} for your yard"
        )
        self.assertIn("Confirm your booking", email["message"])
        self.assertIn("/paystack-checkout/", email["message"])
        self.assertEqual(len(email["attachments"]), 1)

    def test_second_send_reuses_the_open_request(self):
        """A second run finds the open request and sends nothing more."""
        send_payment_request_email("Sales Invoice", self.invoice)
        send_payment_request_email("Sales Invoice", self.invoice)

        self.assertEqual(len(self.requests_for("Sales Invoice", self.invoice)), 1)
        self.assertEqual(len(self.sent_emails()), 1)

    def test_customer_without_email_gets_a_comment(self):
        frappe.db.set_value("Customer", TEST_CUSTOMER, "email_id", None)

        send_payment_request_email("Sales Invoice", self.invoice)

        self.assertEqual(self.requests_for("Sales Invoice", self.invoice), [])
        self.assertTrue(
            frappe.db.exists(
                "Comment",
                {
                    "reference_doctype": "Sales Invoice",
                    "reference_name": self.invoice,
                    "comment_type": "Comment",
                },
            )
        )

    def test_document_paid_before_the_job_runs_is_skipped(self):
        """The job runs after the submit; an invoice paid in between gets no request."""
        frappe.db.set_value("Sales Invoice", self.invoice, "outstanding_amount", 0)

        send_payment_request_email("Sales Invoice", self.invoice)

        self.assertEqual(self.requests_for("Sales Invoice", self.invoice), [])
        self.assertFalse(
            frappe.db.exists(
                "Error Log",
                {"reference_doctype": "Sales Invoice", "reference_name": self.invoice},
            )
        )

    def test_failed_send_leaves_no_request_behind(self):
        """A send that fails inside the request's submit undoes the request, so a retry can send."""
        self.erpnext_enqueue.side_effect = frappe.OutgoingEmailError(
            "no outgoing account"
        )

        send_payment_request_email("Sales Order", self.order)

        self.assertEqual(
            frappe.get_all(
                "Payment Request",
                filters={
                    "reference_doctype": "Sales Order",
                    "reference_name": self.order,
                },
            ),
            [],
        )
        self.assertTrue(
            frappe.db.exists(
                "Error Log",
                {"reference_doctype": "Sales Order", "reference_name": self.order},
            )
        )

    def test_failure_is_logged_against_the_document(self):
        with patch(
            "frappe_paystack.utils.customer_emails.build_payment_request",
            side_effect=Exception("down"),
        ):
            send_payment_request_email("Sales Invoice", self.invoice)

        self.assertTrue(
            frappe.db.exists(
                "Error Log",
                {"reference_doctype": "Sales Invoice", "reference_name": self.invoice},
            )
        )


class TestWhenToSend(CustomerEmailTestCase):
    def invoice_doc(self):
        return frappe.get_doc("Sales Invoice", self.invoice)

    def order_doc(self):
        return frappe.get_doc("Sales Order", self.order)

    def test_unpaid_invoice_and_order_are_due(self):
        self.assertTrue(is_payment_request_email_due(self.invoice_doc()))
        self.assertTrue(is_payment_request_email_due(self.order_doc()))

    def test_each_checkbox_switches_its_own_doctype(self):
        self.switch(invoice=0, order=1)
        self.enqueue.reset_mock()

        queue_payment_request_email(self.invoice_doc())

        self.enqueue.assert_not_called()
        self.assertTrue(is_payment_request_email_due(self.order_doc()))

    def test_a_flagged_document_submits_without_the_email(self):
        doc = self.order_doc()
        doc.flags[SKIP_EMAIL_FLAG] = True
        self.enqueue.reset_mock()

        queue_payment_request_email(doc)
        self.enqueue.assert_not_called()

        queue_payment_request_email(self.order_doc())
        self.enqueue.assert_called_once()

    def test_credit_note_is_skipped(self):
        doc = self.invoice_doc()
        doc.is_return = 1
        self.assertFalse(is_payment_request_email_due(doc))

    def test_paid_invoice_and_order_are_skipped(self):
        invoice = self.invoice_doc()
        invoice.outstanding_amount = 0
        order = self.order_doc()
        order.advance_paid = order.grand_total
        self.assertFalse(is_payment_request_email_due(invoice))
        self.assertFalse(is_payment_request_email_due(order))

    def test_saved_card_skips_a_subscription_invoice_but_never_an_order(self):
        card = CustomerAuthorizationFactory.create(recurring_consent=True)
        self.addCleanup(CustomerAuthorizationFactory.cleanup, card)
        invoice = self.invoice_doc()
        invoice.subscription = "_Test Subscription"

        with patch(AUTO_CHARGE_COMPANIES, return_value=[TEST_COMPANY]):
            self.assertFalse(is_payment_request_email_due(invoice))
            self.assertTrue(is_payment_request_email_due(self.order_doc()))

    def test_a_card_without_consent_still_gets_the_payment_link(self):
        """The card from a one-off payment is not charged, so the customer must be sent the link."""
        card = CustomerAuthorizationFactory.create()
        self.addCleanup(CustomerAuthorizationFactory.cleanup, card)
        invoice = self.invoice_doc()
        invoice.subscription = "_Test Subscription"

        with patch(AUTO_CHARGE_COMPANIES, return_value=[TEST_COMPANY]):
            self.assertTrue(is_payment_request_email_due(invoice))


class TestDefaultMessage(CustomerEmailTestCase):
    def render(self, doctype: str, name: str) -> str:
        """Render the way ERPNext's Payment Request does: `doc` and `payment_url` only."""
        context = {"doc": frappe.get_doc(doctype, name), "payment_url": "https://pay"}
        return frappe.render_template(
            default_payment_request_message(), context, restrict_globals=True
        )

    def test_invoice_message(self):
        message = self.render("Sales Invoice", self.invoice)

        self.assertIn("Invoice number:", message)
        self.assertIn("R1\u00a0000,00", message)
        self.assertIn("https://pay", message)
        self.assertIn("already paid", message)
        self.assertIn("The Evergro Landscapers team", message)
        for old_wording in ("Dear ", "Warm regards", "prompt settlement", "Subscription:"):
            self.assertNotIn(old_wording, message)
        self.assertNotIn("Account Number", message)

    def test_only_a_real_discount_is_the_free_first_cut(self):
        """A rate above the price list gives a negative discount, which is not a free cut."""
        doc = frappe.get_doc("Sales Invoice", self.invoice)
        doc.subscription = "ACC-SUB-TEST"
        context = {"doc": doc, "payment_url": "https://pay"}

        doc.items[0].discount_amount = -12.5
        message = frappe.render_template(
            default_payment_request_message(), context, restrict_globals=True
        )
        self.assertNotIn("first cut is free", message)

        doc.items[0].discount_amount = 50
        message = frappe.render_template(
            default_payment_request_message(), context, restrict_globals=True
        )
        self.assertIn("first cut is free", message)

    def test_a_discount_on_a_later_invoice_is_not_the_free_first_cut(self):
        earlier = SalesInvoiceFactory.create(rate=1000)
        self.addCleanup(SalesInvoiceFactory.cleanup, earlier)
        frappe.db.set_value("Sales Invoice", earlier, "subscription", "ACC-SUB-TEST")
        self.addCleanup(frappe.db.set_value, "Sales Invoice", earlier, "subscription", None)
        doc = frappe.get_doc("Sales Invoice", self.invoice)
        doc.subscription = "ACC-SUB-TEST"
        doc.items[0].discount_amount = 50

        message = frappe.render_template(
            default_payment_request_message(),
            {"doc": doc, "payment_url": "https://pay"},
            restrict_globals=True,
        )

        self.assertNotIn("first cut is free", message)

    def test_order_message_is_due_on_the_service_date(self):
        doc = frappe.get_doc("Sales Order", self.order)
        message = self.render("Sales Order", self.order)

        self.assertIn("Confirm your booking", message)
        self.assertIn("Pay by:", message)
        self.assertIn(paystack_date(doc.delivery_date), message)
        self.assertIn("R800,00", message)
        self.assertIn("Your order is attached", message)

    def test_message_survives_saving(self):
        """Saving the account in Desk keeps the template exactly as written."""
        ensure_message_fields_keep_jinja()
        account = frappe.get_doc(
            "Payment Gateway Account", gateway_account(TEST_COMPANY)
        )
        account.message = default_payment_request_message()
        account.save(ignore_permissions=True)

        self.assertEqual(
            frappe.db.get_value("Payment Gateway Account", account.name, "message"),
            default_payment_request_message(),
        )

    def test_message_is_an_html_code_editor_and_keeps_the_template(self):
        """Phase 4: a Code field shows the Jinja HTML with highlighting, and saving changes nothing."""
        ensure_message_fields_keep_jinja()
        ensure_message_is_code_editor()
        ensure_message_is_code_editor()  # safe to run twice

        field = frappe.get_meta("Payment Gateway Account").get_field("message")
        self.assertEqual(field.fieldtype, "Code")
        self.assertEqual(field.options, "HTML")
        self.assertTrue(field.ignore_xss_filter)

        account = frappe.get_doc("Payment Gateway Account", gateway_account(TEST_COMPANY))
        account.message = default_payment_request_message()
        account.save(ignore_permissions=True)
        self.assertEqual(
            frappe.db.get_value("Payment Gateway Account", account.name, "message"),
            default_payment_request_message(),
        )

    def test_setup_replaces_only_the_erpnext_default(self):
        account = gateway_account(TEST_COMPANY)

        self.set_account_message(ERPNEXT_DEFAULT_MESSAGE)
        ensure_payment_request_message()
        self.assertEqual(
            frappe.db.get_value("Payment Gateway Account", account, "message"),
            default_payment_request_message(),
        )

        frappe.db.set_value(
            "Payment Gateway Account", account, "message", "Staff wrote this"
        )
        ensure_payment_request_message()
        self.assertEqual(
            frappe.db.get_value("Payment Gateway Account", account, "message"),
            "Staff wrote this",
        )


class TestPaymentReceipt(PaystackTestCase):
    """A customer pays an invoice by bank deposit; the receipt Notification thanks them."""

    # Sending the receipt commits, so the contact outlives the test's rollback.
    transient_doctypes = [  # noqa: RUF012 - extends the base class list
        *PaystackTestCase.transient_doctypes,
        "Contact",
    ]

    def setUp(self) -> None:
        super().setUp()
        self.bank = frappe.db.get_value(
            "Account",
            {"company": TEST_COMPANY, "account_type": "Bank", "is_group": 0},
            "name",
        )
        for mode in ("EFT", "Bank Transfer", "Paystack", "Cash"):
            self.ensure_mode(mode)

        self.contact = self.customer_contact()

        ensure_receipt_notification()
        enabled = frappe.db.get_value("Notification", RECEIPT_NOTIFICATION, "enabled")
        self.addCleanup(self.switch_receipts, enabled)
        self.switch_receipts(1)

        self.invoice = SalesInvoiceFactory.create(rate=1500)
        self.addCleanup(SalesInvoiceFactory.cleanup, self.invoice)

    def ensure_mode(self, mode: str) -> None:
        if frappe.db.exists("Mode of Payment", mode):
            return
        frappe.get_doc(
            {"doctype": "Mode of Payment", "mode_of_payment": mode, "type": "Bank"}
        ).insert(ignore_permissions=True)
        self.addCleanup(frappe.delete_doc, "Mode of Payment", mode, force=True)

    def customer_contact(self) -> str:
        """The customer's contact; Create → Payment takes the email from it."""
        contact = frappe.get_doc(
            {
                "doctype": "Contact",
                "first_name": "Receipt",
                "last_name": "Customer",
                "email_ids": [{"email_id": CUSTOMER_EMAIL, "is_primary": 1}],
                "links": [{"link_doctype": "Customer", "link_name": TEST_CUSTOMER}],
            }
        ).insert(ignore_permissions=True)
        return contact.name

    def switch_receipts(self, enabled: int) -> None:
        """Committed, because sending a receipt commits; the site's own setting is restored after."""
        frappe.db.set_value("Notification", RECEIPT_NOTIFICATION, "enabled", enabled)
        frappe.db.commit()  # nosemgrep - restores a shared site record
        frappe.cache.hdel("notifications", "Payment Entry")

    def deposit(self, mode: str, email: bool = True) -> str:
        """Book the invoice's payment the way staff do from Create → Payment, for a bank deposit."""
        entry = get_payment_entry("Sales Invoice", self.invoice)
        entry.mode_of_payment = mode
        entry.paid_to = self.bank
        entry.reference_no = "FNB deposit 4471"
        entry.reference_date = frappe.utils.today()
        entry.contact_person = self.contact if email else None
        entry.insert(ignore_permissions=True)
        entry.submit()
        return entry.name

    def receipts_for(self, entry: str) -> list:
        return frappe.get_all(
            "Communication",
            filters={
                "reference_doctype": "Payment Entry",
                "reference_name": entry,
                "communication_type": "Automated Message",
            },
            fields=["subject", "content", "recipients"],
        )

    def test_a_customer_who_turned_invoice_emails_off_gets_no_receipt(self):
        from portal.services.notifications import save_settings

        ensure_receipt_obeys_notification_settings()
        frappe.cache.hdel("notifications", "Payment Entry")
        save_settings(TEST_CUSTOMER, "email", {"invoices": False})
        self.addCleanup(frappe.db.delete, "Customer Notification Setting", {"customer": TEST_CUSTOMER})

        self.assertEqual(self.receipts_for(self.deposit("EFT")), [])

        save_settings(TEST_CUSTOMER, "email", {"invoices": True})
        self.invoice = SalesInvoiceFactory.create(rate=1500)
        self.addCleanup(SalesInvoiceFactory.cleanup, self.invoice)
        self.assertEqual(len(self.receipts_for(self.deposit("EFT"))), 1)

    def test_setup_removes_the_flag_clause_only_from_the_shipped_condition(self):
        original = frappe.db.get_value("Notification", RECEIPT_NOTIFICATION, "condition")
        # Sending a receipt commits, so a changed condition would outlive the test; put it back.
        self.addCleanup(self.restore_condition, original)
        frappe.db.set_value(
            "Notification", RECEIPT_NOTIFICATION, "condition", RECEIPT_CONDITION + RECEIPT_FLAG_CLAUSE
        )
        ensure_receipt_obeys_notification_settings()
        condition = frappe.db.get_value("Notification", RECEIPT_NOTIFICATION, "condition")
        # Frappe 15.130 refuses a condition that uses a document's flags; this dev site may run an older Frappe
        self.assertEqual(condition, RECEIPT_CONDITION)

        frappe.db.set_value("Notification", RECEIPT_NOTIFICATION, "condition", "doc.mode_of_payment == 'EFT'")
        ensure_receipt_obeys_notification_settings()
        self.assertEqual(
            frappe.db.get_value("Notification", RECEIPT_NOTIFICATION, "condition"), "doc.mode_of_payment == 'EFT'"
        )

    def restore_condition(self, condition: str) -> None:
        frappe.db.set_value("Notification", RECEIPT_NOTIFICATION, "condition", condition)
        frappe.db.commit()  # nosemgrep - restores a shared site record
        frappe.cache.hdel("notifications", "Payment Entry")

    def test_bank_deposits_and_paystack_get_a_receipt(self):
        for mode in ("EFT", "Bank Transfer", "Paystack"):
            with self.subTest(mode=mode):
                self.invoice = SalesInvoiceFactory.create(rate=1500)
                self.addCleanup(SalesInvoiceFactory.cleanup, self.invoice)
                entry = self.deposit(mode)

                [receipt] = self.receipts_for(entry)
                self.assertEqual(
                    receipt.subject, f"Evergro Landscapers: Receipt {entry} for your payment"
                )
                self.assertIn(CUSTOMER_EMAIL, receipt.recipients)
                self.assertIn(self.invoice, receipt.content)
                paid = frappe.get_doc("Payment Entry", entry).get_formatted(
                    "paid_amount"
                )
                self.assertIn(paid, receipt.content)
                self.assertIn(mode, receipt.content)
                self.assertIn("Warm regards", receipt.content)
                self.assertIn(
                    "https://g.page/r/CfVHT0_brpCKEBM/review", receipt.content
                )

    def test_cash_gets_no_receipt(self):
        self.assertEqual(self.receipts_for(self.deposit("Cash")), [])

    def test_payment_without_contact_email_gets_no_receipt(self):
        self.assertEqual(self.receipts_for(self.deposit("EFT", email=False)), [])

    def test_switched_off_sends_nothing(self):
        self.switch_receipts(0)
        self.assertEqual(self.receipts_for(self.deposit("EFT")), [])

    def test_setup_creates_it_switched_off_and_keeps_edits(self):
        """Run against a throwaway name, so the site's own receipt is never touched."""
        name = "_Test Payment Received"
        self.addCleanup(frappe.delete_doc, "Notification", name, force=True)

        with patch("frappe_paystack.setup.RECEIPT_NOTIFICATION", name):
            ensure_receipt_notification()
            self.assertFalse(frappe.db.get_value("Notification", name, "enabled"))

            frappe.db.set_value("Notification", name, "subject", "Edited")
            ensure_receipt_notification()

        self.assertEqual(frappe.db.get_value("Notification", name, "subject"), "Edited")


class TestPaymentRequestEmailFailure(CustomerEmailTestCase):
    """A commit inside the send released the savepoint, so the rollback raised MySQL 1305 (spec 012)."""

    def test_a_lost_savepoint_is_logged_and_does_not_raise(self):
        def commit_then_fail(*args, **kwargs):
            frappe.db.sql("release savepoint payment_request_email")
            raise frappe.ValidationError("down")

        with patch(
            "frappe_paystack.utils.customer_emails.build_payment_request", side_effect=commit_then_fail
        ):
            send_payment_request_email("Sales Invoice", self.invoice)

        # The whole transaction rolled back, so the invoice is gone too and the log cannot point at it
        title = f"Paystack payment request email failed: {self.invoice}"
        self.assertTrue(frappe.db.exists("Error Log", {"method": title}))
