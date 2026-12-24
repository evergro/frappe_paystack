"""Which email each customer kind gets, and the card notice and plain invoice themselves (spec 006)."""

import re
from datetime import datetime
from unittest.mock import patch

import frappe
from frappe.utils import add_days, today

from portal.services.notifications import save_settings

from frappe_paystack.tests import test_customer_emails as base
from frappe_paystack.tests.test_base import BaseTestCase
from frappe_paystack.tests.factories import (
    TEST_COMPANY,
    TEST_CUSTOMER,
    CustomerAuthorizationFactory,
    cleanup_doc,
)
from frappe_paystack.utils.customer_emails import (
    CARD_NOTICE,
    PAYMENT_LINK,
    PLAIN_INVOICE,
    get_email_kind,
    queue_payment_request_email,
)
from frappe_paystack.utils.notification_settings import is_email_allowed, set_receipt_recipient
from frappe_paystack.utils.email_text import paystack_date
from frappe_paystack.utils.customer_kind import commercial_groups, is_commercial
from frappe_paystack.utils.invoice_emails import (
    get_next_charge_date,
    render_invoice_email,
    send_invoice_notice,
)
from frappe_paystack.utils.printing import paystack_invoice_lines
from frappe_paystack.utils.subscription import collectable_card

COMMERCIAL_GROUP = "_Test Paystack Commercial"
COMMERCIAL_CHILD_GROUP = "_Test Paystack Commercial Child"
BACKGROUND_COLOUR = re.compile(r"background-color:\s*(#[0-9a-fA-F]{3,6});")
EMAIL_TEMPLATES = (
    "payment_request_message",
    "payment_received",
    "invoice_layout",
    "invoice_card_notice",
    "invoice_plain",
)


def get_backgrounds_without_gradient(html: str) -> list[str]:
    """Colours drawn as a plain background-color, which Gmail's dark mode recolours."""
    missing = []
    for match in BACKGROUND_COLOUR.finditer(html):
        gradient = f"background-image: linear-gradient({match[1]}, {match[1]});"
        if not html[match.end() :].lstrip().startswith(gradient):
            missing.append(match[1])
    return missing


AUTHORIZATION_CODE = "AUTH_secret_code_9876"
SENDMAIL = "frappe_paystack.utils.invoice_emails.send_recorded_email"
ATTACH_PRINT = "frappe_paystack.utils.invoice_emails.frappe.attach_print"
PDF = {"fname": "invoice.pdf", "fcontent": b"%PDF"}


class InvoiceEmailTestCase(base.CustomerEmailTestCase):
    """The customer email fixture plus a subscription invoice and a commercial customer group."""

    def setUp(self) -> None:
        super().setUp()
        charge = patch(base.AUTO_CHARGE_COMPANIES, return_value=[TEST_COMPANY])
        charge.start()
        self.addCleanup(charge.stop)

    def subscription_invoice(self):
        doc = frappe.get_doc("Sales Invoice", self.invoice)
        doc.subscription = "_Test Subscription"
        return doc

    def give_card(self, consent: bool) -> str:
        card = CustomerAuthorizationFactory.create(
            authorization_code=AUTHORIZATION_CODE, recurring_consent=consent
        )
        self.addCleanup(CustomerAuthorizationFactory.cleanup, card)
        return card

    def make_commercial(self) -> None:
        """Put the test customer in a child of a group the gateway lists as commercial."""
        for name, parent in (
            (COMMERCIAL_GROUP, "All Customer Groups"),
            (COMMERCIAL_CHILD_GROUP, COMMERCIAL_GROUP),
        ):
            group = frappe.get_doc(
                {"doctype": "Customer Group", "customer_group_name": name, "parent_customer_group": parent}
            ).insert(ignore_permissions=True)
            self.addCleanup(cleanup_doc, "Customer Group", group.name)
        setting = frappe.get_doc("Paystack Gateway Setting", self.gateway)
        setting.append("commercial_customer_groups", {"customer_group": COMMERCIAL_GROUP})
        setting.save(ignore_permissions=True)
        # Runs before the groups are deleted, so no row points at a group that is gone.
        self.addCleanup(frappe.db.delete, "Paystack Customer Group", {"parent": self.gateway})
        previous = frappe.db.get_value("Customer", TEST_CUSTOMER, "customer_group")
        self.addCleanup(frappe.db.set_value, "Customer", TEST_CUSTOMER, "customer_group", previous)
        frappe.db.set_value("Customer", TEST_CUSTOMER, "customer_group", COMMERCIAL_CHILD_GROUP)


class TestNotificationSettings(InvoiceEmailTestCase):
    """A customer who turned Invoices and payments off in the portal (portal spec 018)."""

    def turn_invoice_emails_off(self) -> None:
        save_settings(TEST_CUSTOMER, "email", {"invoices": False})
        self.addCleanup(frappe.db.delete, "Customer Notification Setting", {"customer": TEST_CUSTOMER})

    def make_payment(self, contact_email: str | None = None):
        previous = frappe.db.get_value("Customer", TEST_CUSTOMER, "email_id")
        self.addCleanup(frappe.db.set_value, "Customer", TEST_CUSTOMER, "email_id", previous)
        frappe.db.set_value("Customer", TEST_CUSTOMER, "email_id", "receipts@example.com")
        return frappe.get_doc(
            {
                "doctype": "Payment Entry",
                "payment_type": "Receive",
                "party_type": "Customer",
                "party": TEST_CUSTOMER,
                "contact_email": contact_email,
            }
        )

    def test_a_receipt_without_a_contact_email_goes_to_the_customers(self):
        payment = self.make_payment()
        set_receipt_recipient(payment)
        self.assertEqual(payment.contact_email, "receipts@example.com")

        payment = self.make_payment("chosen@example.com")
        set_receipt_recipient(payment)
        self.assertEqual(payment.contact_email, "chosen@example.com")

    def test_an_opted_out_customer_gets_no_receipt_address(self):
        self.turn_invoice_emails_off()
        payment = self.make_payment()

        set_receipt_recipient(payment)

        self.assertIsNone(payment.contact_email)

    def test_a_customer_who_wants_invoices_still_gets_the_link(self):
        save_settings(TEST_CUSTOMER, "email", {"invoices": True})
        self.addCleanup(frappe.db.delete, "Customer Notification Setting", {"customer": TEST_CUSTOMER})

        self.assertEqual(get_email_kind(self.subscription_invoice()), PAYMENT_LINK)

    def test_the_invoice_email_always_goes_out_even_after_an_opt_out(self):
        """The terms rely on the customer receiving the invoice (owner, 2026-12-01)."""
        self.turn_invoice_emails_off()

        self.assertEqual(get_email_kind(frappe.get_doc("Sales Invoice", self.invoice)), PAYMENT_LINK)
        self.assertEqual(get_email_kind(frappe.get_doc("Sales Order", self.order)), PAYMENT_LINK)

    def test_the_plain_invoice_always_goes_out_even_after_an_opt_out(self):
        self.make_commercial()
        self.turn_invoice_emails_off()

        self.assertEqual(get_email_kind(frappe.get_doc("Sales Invoice", self.invoice)), PLAIN_INVOICE)

    def test_the_card_notice_is_always_sent(self):
        self.give_card(consent=True)
        self.turn_invoice_emails_off()

        self.assertEqual(get_email_kind(self.subscription_invoice()), CARD_NOTICE)

    def test_without_the_portal_every_optional_email_is_allowed(self):
        self.turn_invoice_emails_off()

        self.assertFalse(is_email_allowed(TEST_CUSTOMER, "invoices"))
        with patch(
            "frappe_paystack.utils.notification_settings.frappe.get_installed_apps", return_value=["erpnext"]
        ):
            self.assertTrue(is_email_allowed(TEST_CUSTOMER, "invoices"))


class TestWhichEmail(InvoiceEmailTestCase):
    def test_an_ordinary_invoice_gets_the_payment_link(self):
        self.assertEqual(get_email_kind(self.subscription_invoice()), PAYMENT_LINK)

    def test_a_consented_card_gets_the_card_notice(self):
        self.give_card(consent=True)

        self.assertEqual(get_email_kind(self.subscription_invoice()), CARD_NOTICE)

    def test_an_unconsented_card_gets_the_payment_link(self):
        self.give_card(consent=False)

        self.assertEqual(get_email_kind(self.subscription_invoice()), PAYMENT_LINK)

    def test_a_card_never_changes_an_invoice_no_subscription_raised(self):
        self.give_card(consent=True)

        self.assertEqual(get_email_kind(frappe.get_doc("Sales Invoice", self.invoice)), PAYMENT_LINK)

    def test_a_commercial_customer_gets_the_plain_invoice(self):
        self.make_commercial()

        self.assertEqual(get_email_kind(frappe.get_doc("Sales Invoice", self.invoice)), PLAIN_INVOICE)

    def test_a_commercial_customer_gets_the_plain_invoice_even_with_a_consented_card(self):
        self.make_commercial()
        self.give_card(consent=True)
        invoice = self.subscription_invoice()

        self.assertEqual(get_email_kind(invoice), PLAIN_INVOICE)
        self.assertIsNone(collectable_card(invoice))

    def test_a_commercial_order_gets_no_payment_email(self):
        self.make_commercial()

        self.assertIsNone(get_email_kind(base.frappe.get_doc("Sales Order", self.order)))

    def test_commercial_groups_come_from_the_setting(self):
        self.assertEqual(commercial_groups(TEST_COMPANY), set())
        self.assertFalse(is_commercial(TEST_CUSTOMER, TEST_COMPANY))

        self.make_commercial()

        self.assertEqual(commercial_groups(TEST_COMPANY), {COMMERCIAL_GROUP, COMMERCIAL_CHILD_GROUP})
        self.assertTrue(is_commercial(TEST_CUSTOMER, TEST_COMPANY))

    def test_a_switched_off_gateway_sends_no_email_of_any_kind(self):
        self.make_commercial()
        self.switch(invoice=0, order=0)

        self.assertIsNone(get_email_kind(frappe.get_doc("Sales Invoice", self.invoice)))


class TestInvoiceLines(InvoiceEmailTestCase):
    def test_the_email_lists_the_rows_another_app_names(self):
        row = frappe._dict(item_name="_Test Customer Words", amount=12)
        hooks = {"paystack_invoice_lines": ["app.get_lines"]}
        with (
            patch("frappe_paystack.utils.printing.frappe.get_hooks", side_effect=lambda name: hooks[name]),
            patch("frappe_paystack.utils.printing.frappe.get_attr", return_value=lambda doc: [row]),
        ):
            rows = paystack_invoice_lines(frappe.get_doc("Sales Invoice", self.invoice))
        self.assertEqual(rows, [row])

    def test_without_a_hook_the_email_lists_the_invoice_rows(self):
        doc = frappe.get_doc("Sales Invoice", self.invoice)
        with patch("frappe_paystack.utils.printing.frappe.get_hooks", return_value=[]):
            self.assertEqual(paystack_invoice_lines(doc), doc.items)


class TestQueueing(InvoiceEmailTestCase):
    def queued_job(self) -> str:
        return self.enqueue.call_args.args[0]

    def test_a_card_customer_is_queued_for_the_notice_with_no_payment_request(self):
        self.give_card(consent=True)

        queue_payment_request_email(self.subscription_invoice())

        self.assertEqual(self.queued_job(), "frappe_paystack.utils.invoice_emails.send_invoice_notice")
        self.assertEqual(self.requests_for("Sales Invoice", self.invoice), [])

    def test_a_commercial_customer_is_queued_for_the_plain_invoice(self):
        self.make_commercial()

        queue_payment_request_email(frappe.get_doc("Sales Invoice", self.invoice))

        self.assertEqual(self.queued_job(), "frappe_paystack.utils.invoice_emails.send_invoice_notice")

    def test_an_ordinary_customer_is_queued_for_the_payment_link(self):
        queue_payment_request_email(frappe.get_doc("Sales Invoice", self.invoice))

        self.assertEqual(
            self.queued_job(), "frappe_paystack.utils.customer_emails.send_payment_request_email"
        )


class TestCardNotice(InvoiceEmailTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.give_card(consent=True)
        self.message = render_invoice_email(self.subscription_invoice(), CARD_NOTICE)

    def test_brand_colours_carry_a_gradient_for_gmail_dark_mode(self):
        self.assertIn("background-image: linear-gradient(#fff9d9, #fff9d9)", self.message)
        self.assertEqual(get_backgrounds_without_gradient(self.message), [])

    def test_it_names_the_card_the_amount_and_when(self):
        self.assertIn("Visa card ending 4081", self.message)
        self.assertIn("R1\u00a0000,00", self.message)
        self.assertIn("at 12:00", self.message)
        self.assertIn(paystack_date(today()), self.message)

    def test_it_tells_the_customer_what_to_do_about_another_card(self):
        self.assertIn("use another card", self.message)
        self.assertIn("WhatsApp", self.message)

    def test_it_has_no_payment_link_and_never_shows_the_authorization_code(self):
        for forbidden in ("Pay Now", "PAY NOW", "paystack-checkout", "Secure Payment", AUTHORIZATION_CODE):
            self.assertNotIn(forbidden, self.message)

    def test_it_keeps_the_look_of_the_payment_email(self):
        for expected in (
            "Invoice summary",
            "What this invoice is for",
            "attached to this email as a PDF",
            "Good to know",
        ):
            self.assertIn(expected, self.message)
        self.assertIn("#073b24", self.message)

    def test_it_never_says_first_cut_is_on_us(self):
        doc = self.subscription_invoice()
        doc.items[0].discount_amount = 50

        self.assertNotIn("first cut", render_invoice_email(doc, CARD_NOTICE))

    def test_an_invoice_due_today_is_charged_today_before_noon_and_tomorrow_after(self):
        doc = self.subscription_invoice()
        doc.due_date = today()
        morning = datetime.fromisoformat(f"{today()} 09:00:00")
        afternoon = datetime.fromisoformat(f"{today()} 13:00:00")

        with patch("frappe_paystack.utils.invoice_emails.now_datetime", return_value=morning):
            self.assertEqual(str(get_next_charge_date(doc)), today())
        with patch("frappe_paystack.utils.invoice_emails.now_datetime", return_value=afternoon):
            self.assertEqual(str(get_next_charge_date(doc)), add_days(today(), 1))

    def test_a_future_due_date_is_the_charge_date(self):
        doc = self.subscription_invoice()
        doc.due_date = add_days(today(), 10)

        self.assertEqual(str(get_next_charge_date(doc)), add_days(today(), 10))


class TestPlainInvoice(InvoiceEmailTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.make_commercial()
        self.doc = frappe.get_doc("Sales Invoice", self.invoice)
        self.message = render_invoice_email(self.doc, PLAIN_INVOICE)

    def test_brand_colours_carry_a_gradient_for_gmail_dark_mode(self):
        self.assertIn("background-image: linear-gradient(#073b24, #073b24)", self.message)
        self.assertEqual(get_backgrounds_without_gradient(self.message), [])

    def test_it_asks_for_an_eft_with_the_invoice_number(self):
        self.assertIn("pay by EFT", self.message)
        number = f'<span style="white-space: nowrap;">{self.invoice}</span>'
        self.assertIn(f"use {number} as the payment reference", self.message)
        self.assertIn("R1\u00a0000,00", self.message)

    def test_it_has_no_payment_link(self):
        for forbidden in ("Pay Now", "PAY NOW", "paystack-checkout", "Secure Payment", "payment_url"):
            self.assertNotIn(forbidden, self.message)

    def test_it_has_the_summary_services_pdf_note_and_contacts(self):
        for expected in (
            "Invoice summary",
            "What this invoice is for",
            "attached to this email as a PDF",
            "082 925 4447",
        ):
            self.assertIn(expected, self.message)

    def test_it_never_says_first_cut_is_on_us(self):
        self.doc.subscription = "_Test Subscription"
        self.doc.items[0].discount_amount = 50

        self.assertNotIn("first cut", render_invoice_email(self.doc, PLAIN_INVOICE))

    def test_it_is_sent_with_the_pdf_and_makes_no_payment_request(self):
        with patch(SENDMAIL) as sendmail, patch(ATTACH_PRINT, return_value=PDF):
            send_invoice_notice("Sales Invoice", self.invoice)

        kwargs = sendmail.call_args.kwargs
        self.assertEqual(kwargs["recipients"], base.CUSTOMER_EMAIL)
        self.assertEqual(kwargs["attachments"], [PDF])
        self.assertEqual(kwargs["subject"], f"Evergro Landscapers: Invoice {self.invoice} for your property")
        self.assertNotIn("paystack-checkout", kwargs["message"])
        self.assertEqual(self.requests_for("Sales Invoice", self.invoice), [])

    def test_a_customer_without_an_email_gets_a_comment(self):
        frappe.db.set_value("Customer", TEST_CUSTOMER, "email_id", None)

        with patch(SENDMAIL) as sendmail, patch(ATTACH_PRINT, return_value=PDF):
            send_invoice_notice("Sales Invoice", self.invoice)

        sendmail.assert_not_called()
        comments = frappe.get_all(
            "Comment",
            filters={"reference_doctype": "Sales Invoice", "reference_name": self.invoice},
            pluck="content",
        )
        self.assertTrue(any("No invoice email sent" in comment for comment in comments))


class TestCardNoticeIsSent(InvoiceEmailTestCase):
    def test_it_is_sent_with_the_pdf_and_no_payment_request(self):
        self.give_card(consent=True)
        self.addCleanup(frappe.db.set_value, "Sales Invoice", self.invoice, "subscription", None)
        frappe.db.set_value("Sales Invoice", self.invoice, "subscription", "_Test Subscription")

        with patch(SENDMAIL) as sendmail, patch(ATTACH_PRINT, return_value=PDF):
            send_invoice_notice("Sales Invoice", self.invoice)

        kwargs = sendmail.call_args.kwargs
        self.assertEqual(kwargs["attachments"], [PDF])
        self.assertIn("Paid by your card", kwargs["message"])
        self.assertEqual(self.requests_for("Sales Invoice", self.invoice), [])


class TestEmailTemplatesInDarkMode(BaseTestCase):
    def test_every_background_colour_has_a_matching_gradient(self):
        """The payment request, receipt and invoice templates, as staff paste them into Desk."""
        for name in EMAIL_TEMPLATES:
            path = frappe.get_app_path("frappe_paystack", "templates", "emails", f"{name}.html")
            html = frappe.read_file(path)
            self.assertEqual(get_backgrounds_without_gradient(html), [], name)
