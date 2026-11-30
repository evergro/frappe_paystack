"""Customer emails rendered from Email Templates (spec 001)."""

from unittest.mock import patch

import frappe

from frappe_paystack.setup import ensure_email_templates
from frappe_paystack.tests.factories import (
    TEST_COMPANY,
    TEST_CUSTOMER,
    CustomerAuthorizationFactory,
    GatewaySettingFactory,
    SalesInvoiceFactory,
    SalesOrderFactory,
    cleanup_doc,
)
from frappe_paystack.tests.test_base import PaystackTestCase
from frappe_paystack.utils import customer_emails
from frappe_paystack.utils.customer_emails import (
    is_payment_request_email_due,
    queue_payment_request_email,
    send_payment_request_email,
    template_context,
)

TEMPLATE = "_Test Paystack Invoice Email"
CUSTOMER_EMAIL = "invoice.customer@example.com"
AUTO_CHARGE_COMPANIES = "frappe_paystack.utils.subscription.auto_charge_companies"


class CustomerEmailTestCase(PaystackTestCase):
    """A gateway that names an invoice template, and a customer with an email."""

    def setUp(self) -> None:
        super().setUp()
        self.gateway = GatewaySettingFactory.create()
        self.addCleanup(GatewaySettingFactory.cleanup, self.gateway)
        self.create_template()
        self.set_invoice_template(TEMPLATE)

        self.previous_email = frappe.db.get_value("Customer", TEST_CUSTOMER, "email_id")
        frappe.db.set_value("Customer", TEST_CUSTOMER, "email_id", CUSTOMER_EMAIL)
        self.addCleanup(
            frappe.db.set_value,
            "Customer",
            TEST_CUSTOMER,
            "email_id",
            self.previous_email,
        )

        # Submitting an invoice enqueues the email; the tests send it themselves.
        enqueue = patch("frappe.enqueue")
        self.enqueue = enqueue.start()
        self.addCleanup(enqueue.stop)

        self.invoice = SalesInvoiceFactory.create(rate=1000)
        self.addCleanup(SalesInvoiceFactory.cleanup, self.invoice)

    def create_template(self) -> None:
        if frappe.db.exists("Email Template", TEMPLATE):
            return
        frappe.get_doc(
            {
                "doctype": "Email Template",
                "name": TEMPLATE,
                "subject": "Invoice {{ name }}",
                "use_html": 1,
                "response_html": "Dear {{ customer_name }}, pay {{ amount }} at {{ payment_url }}",
            }
        ).insert(ignore_permissions=True)
        self.addCleanup(cleanup_doc, "Email Template", TEMPLATE)

    def set_invoice_template(self, template) -> None:
        frappe.db.set_value(
            "Paystack Gateway Setting",
            self.gateway,
            "sales_invoice_email_template",
            template,
        )

    def invoice_doc(self):
        return frappe.get_doc("Sales Invoice", self.invoice)

    def sent_communications(self) -> list:
        return frappe.get_all(
            "Communication",
            filters={
                "reference_doctype": "Sales Invoice",
                "reference_name": self.invoice,
            },
            fields=["name", "subject", "content", "recipients"],
        )

    def payment_requests(self) -> list:
        return frappe.get_all(
            "Payment Request",
            filters={
                "reference_doctype": "Sales Invoice",
                "reference_name": self.invoice,
                "docstatus": 1,
            },
            pluck="name",
        )


class TestPaymentRequestEmail(CustomerEmailTestCase):
    def test_submit_queues_the_email_after_commit(self):
        """Submitting an invoice enqueues its email to run once the submit commits."""
        calls = [
            c
            for c in self.enqueue.call_args_list
            if c.kwargs.get("name") == self.invoice
        ]
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].kwargs["enqueue_after_commit"])

    def test_email_renders_template_with_payment_link(self):
        """The template sees the invoice fields at the top level and the Paystack link."""
        send_payment_request_email("Sales Invoice", self.invoice)

        [communication] = self.sent_communications()
        self.assertEqual(communication.subject, f"Invoice {self.invoice}")
        self.assertIn(CUSTOMER_EMAIL, communication.recipients)
        self.assertIn(f"Dear {TEST_CUSTOMER}", communication.content)
        self.assertIn("/paystack-checkout/", communication.content)

    def test_email_attaches_the_invoice_pdf(self):
        """The email is sent with the invoice's default print format as a PDF."""
        with patch.object(customer_emails, "make_communication") as make:
            send_payment_request_email("Sales Invoice", self.invoice)

        kwargs = make.call_args.kwargs
        self.assertTrue(kwargs["send_email"])
        self.assertEqual(
            kwargs["print_format"],
            frappe.get_meta("Sales Invoice").default_print_format or "Standard",
        )
        self.assertEqual(kwargs["recipients"], [CUSTOMER_EMAIL])

    def test_resend_reuses_the_open_payment_request(self):
        """A second send links the same Payment Request instead of raising another."""
        send_payment_request_email("Sales Invoice", self.invoice)
        send_payment_request_email("Sales Invoice", self.invoice)

        self.assertEqual(len(self.payment_requests()), 1)
        self.assertEqual(len(self.sent_communications()), 2)

    def test_customer_without_email_gets_a_comment(self):
        """No address means no email, and a comment on the invoice says why."""
        frappe.db.set_value("Customer", TEST_CUSTOMER, "email_id", None)

        send_payment_request_email("Sales Invoice", self.invoice)

        self.assertEqual(self.sent_communications(), [])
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

    def test_failure_is_logged_against_the_invoice(self):
        """A send that fails leaves an Error Log on the invoice instead of raising."""
        with patch.object(
            customer_emails,
            "payment_request_checkout_url",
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
    def test_unpaid_invoice_is_due(self):
        self.assertTrue(is_payment_request_email_due(self.invoice_doc()))

    def test_empty_setting_sends_nothing(self):
        self.set_invoice_template(None)
        self.enqueue.reset_mock()

        queue_payment_request_email(self.invoice_doc())

        self.assertFalse(is_payment_request_email_due(self.invoice_doc()))
        self.enqueue.assert_not_called()

    def test_credit_note_is_skipped(self):
        doc = self.invoice_doc()
        doc.is_return = 1
        self.assertFalse(is_payment_request_email_due(doc))

    def test_paid_invoice_is_skipped(self):
        doc = self.invoice_doc()
        doc.outstanding_amount = 0
        self.assertFalse(is_payment_request_email_due(doc))

    def test_invoice_a_saved_card_will_pay_is_skipped(self):
        """A subscription invoice the auto-charge job will collect gets no link."""
        card = CustomerAuthorizationFactory.create()
        self.addCleanup(CustomerAuthorizationFactory.cleanup, card)
        doc = self.invoice_doc()
        doc.subscription = "_Test Subscription"

        with patch(AUTO_CHARGE_COMPANIES, return_value=[TEST_COMPANY]):
            self.assertFalse(is_payment_request_email_due(doc))
        with patch(AUTO_CHARGE_COMPANIES, return_value=[]):
            self.assertTrue(is_payment_request_email_due(doc))


class TestTemplates(CustomerEmailTestCase):
    def test_context_has_fields_doc_and_extras(self):
        doc = self.invoice_doc()
        context = template_context(doc, {"payment_url": "https://pay"})

        self.assertEqual(context["customer_name"], doc.customer_name)
        self.assertEqual(context["grand_total"], doc.grand_total)
        self.assertIs(context["doc"], doc)
        self.assertEqual(context["payment_url"], "https://pay")

    def test_default_template_renders(self):
        """The shipped Invoice - Pay Online template renders against a real invoice."""
        ensure_email_templates()
        template = frappe.get_doc("Email Template", "Invoice - Pay Online")
        doc = self.invoice_doc()

        email = template.get_formatted_email(
            template_context(
                doc, {"payment_url": "https://pay", "amount": "R 1,000.00"}
            )
        )

        self.assertIn(self.invoice, email["subject"])
        self.assertIn("https://pay", email["message"])
        self.assertIn("already paid", email["message"])
        self.assertNotIn("Account Number", email["message"])
        self.assertIn("Warm regards", email["message"])
        self.assertIn("All rights reserved", email["message"])

    def test_default_templates_keep_staff_edits(self):
        """Running the setup again never overwrites a template staff changed."""
        ensure_email_templates()
        subject = frappe.db.get_value(
            "Email Template", "Invoice - Pay Online", "subject"
        )
        self.addCleanup(
            frappe.db.set_value,
            "Email Template",
            "Invoice - Pay Online",
            "subject",
            subject,
        )
        frappe.db.set_value(
            "Email Template", "Invoice - Pay Online", "subject", "Edited"
        )

        ensure_email_templates()

        self.assertEqual(
            frappe.db.get_value("Email Template", "Invoice - Pay Online", "subject"),
            "Edited",
        )


class TestSalesOrderEmail(CustomerEmailTestCase):
    """A Sales Order emails its PDF and a Paystack link through the same code."""

    def setUp(self) -> None:
        super().setUp()
        self.set_order_template(TEMPLATE)
        self.order = SalesOrderFactory.create(rate=800)
        self.addCleanup(SalesOrderFactory.cleanup, self.order)

    def set_order_template(self, template) -> None:
        frappe.db.set_value(
            "Paystack Gateway Setting",
            self.gateway,
            "sales_order_email_template",
            template,
        )

    def order_doc(self):
        return frappe.get_doc("Sales Order", self.order)

    def test_submit_queues_the_email_after_commit(self):
        calls = [
            c
            for c in self.enqueue.call_args_list
            if c.kwargs.get("doctype") == "Sales Order"
            and c.kwargs.get("name") == self.order
        ]
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].kwargs["enqueue_after_commit"])

    def test_email_renders_template_with_payment_link(self):
        send_payment_request_email("Sales Order", self.order)

        [communication] = frappe.get_all(
            "Communication",
            filters={"reference_doctype": "Sales Order", "reference_name": self.order},
            fields=["subject", "content", "recipients"],
        )
        self.assertEqual(communication.subject, f"Invoice {self.order}")
        self.assertIn(CUSTOMER_EMAIL, communication.recipients)
        self.assertIn("/paystack-checkout/", communication.content)
        self.assertTrue(
            frappe.db.exists(
                "Payment Request",
                {"reference_doctype": "Sales Order", "reference_name": self.order},
            )
        )

    def test_unpaid_order_is_due(self):
        self.assertTrue(is_payment_request_email_due(self.order_doc()))

    def test_empty_setting_sends_nothing(self):
        """The order template is its own switch, apart from the invoice one."""
        self.set_order_template(None)
        self.assertFalse(is_payment_request_email_due(self.order_doc()))
        self.assertTrue(is_payment_request_email_due(self.invoice_doc()))

    def test_paid_order_is_skipped(self):
        doc = self.order_doc()
        doc.advance_paid = doc.grand_total
        self.assertFalse(is_payment_request_email_due(doc))

    def test_customer_with_a_saved_card_still_gets_the_email(self):
        """A saved card is charged only for subscription invoices, never for an order."""
        card = CustomerAuthorizationFactory.create()
        self.addCleanup(CustomerAuthorizationFactory.cleanup, card)

        with patch(AUTO_CHARGE_COMPANIES, return_value=[TEST_COMPANY]):
            self.assertTrue(is_payment_request_email_due(self.order_doc()))

    def test_context_has_order_fields(self):
        doc = self.order_doc()
        context = template_context(doc, {"payment_url": "https://pay"})

        self.assertEqual(context["transaction_date"], doc.transaction_date)
        self.assertEqual(context["delivery_date"], doc.delivery_date)
        self.assertIs(context["doc"], doc)

    def test_default_template_renders(self):
        """The shipped Sales Order - Pay Online template renders against a real order."""
        ensure_email_templates()
        template = frappe.get_doc("Email Template", "Sales Order - Pay Online")

        email = template.get_formatted_email(
            template_context(
                self.order_doc(), {"payment_url": "https://pay", "amount": "R 800.00"}
            )
        )

        self.assertIn(self.order, email["subject"])
        self.assertIn("https://pay", email["message"])
        self.assertIn("R 800.00", email["message"])
        self.assertIn("already paid", email["message"])
        self.assertIn("CONFIRM SCHEDULE", email["message"])
        self.assertIn(self.order_doc().get_formatted("delivery_date"), email["message"])
        self.assertNotIn("Account Number", email["message"])
        self.assertIn("Warm regards", email["message"])
