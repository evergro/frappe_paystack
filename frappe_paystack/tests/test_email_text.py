"""The words every customer email shares (spec 013)."""

from datetime import date
from unittest.mock import patch

import frappe

from frappe_paystack.tests.factories import GatewaySettingFactory
from frappe_paystack.tests.test_base import PaystackTestCase
from frappe_paystack.utils import email_text

COMMERCIAL = "frappe_paystack.utils.email_text.is_commercial"


class TestEmailText(PaystackTestCase):
    def test_money_is_written_the_south_african_way(self):
        self.assertEqual(email_text.paystack_money(1250), "R1\u00a0250,00")
        self.assertEqual(email_text.paystack_money(0.5), "R0,50")
        self.assertEqual(email_text.paystack_money(None), "R0,00")
        self.assertEqual(email_text.paystack_money(1234567.891), "R1\u00a0234\u00a0567,89")

    def test_a_date_is_the_weekday_and_the_day_and_the_month(self):
        this_year = date(date.today().year, 1, 5)
        self.assertEqual(email_text.paystack_date(this_year), f"{this_year:%A} 5 January")
        self.assertEqual(email_text.paystack_date(date(2031, 1, 5)), "Sunday 5 January 2031")

    def test_a_home_is_greeted_by_first_name(self):
        doc = frappe._dict(customer="Thandi", customer_name="Thandi Nkosi", company="Evergro")
        with patch(COMMERCIAL, return_value=False):
            self.assertEqual(email_text.paystack_greeting(doc), "Hi Thandi,")
            self.assertEqual(
                email_text.paystack_greeting(frappe._dict(customer="X", company="E")), "Hi there,"
            )

    def test_a_receipt_greets_the_party(self):
        doc = frappe._dict(party="Thandi", party_name="Thandi Nkosi", company="Evergro")
        with patch(COMMERCIAL, return_value=False):
            self.assertEqual(email_text.paystack_greeting(doc), "Hi Thandi,")

    def test_a_business_is_greeted_by_its_contact_person_never_its_name(self):
        doc = frappe._dict(customer="Acme", customer_name="Acme Holdings", company="Evergro")
        with patch(COMMERCIAL, return_value=True):
            self.assertEqual(email_text.paystack_greeting(doc), "Hi there,")

    def test_a_home_has_a_yard_and_a_business_a_property(self):
        doc = frappe._dict(customer="Thandi", company="Evergro")
        with patch(COMMERCIAL, return_value=False):
            self.assertEqual(email_text.paystack_place(doc), "yard")
        with patch(COMMERCIAL, return_value=True):
            self.assertEqual(email_text.paystack_place(doc), "property")

    def test_the_subject_names_the_company_and_the_invoice(self):
        doc = frappe._dict(doctype="Sales Invoice", name="IN261214", customer="Thandi", company="Evergro")
        with patch(COMMERCIAL, return_value=False):
            self.assertEqual(
                email_text.get_subject(doc), "Evergro Landscapers: Invoice IN261214 for your yard"
            )

    def test_the_terms_come_from_the_settings(self):
        gateway = GatewaySettingFactory.create()
        self.addCleanup(GatewaySettingFactory.cleanup, gateway)
        company = frappe.db.get_value("Paystack Gateway Setting", gateway, "company")
        frappe.db.set_value(
            "Paystack Gateway Setting",
            gateway,
            {"third_reminder_days": 21, "late_fee_percent": 12.5, "service_pause_days": 40},
        )

        terms = email_text.paystack_terms(company)

        self.assertEqual((terms.fee_days, terms.fee_percent, terms.pause_days), (21, "12.5", 40))
