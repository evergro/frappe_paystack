"""The consent every saved card carries, and the wording the customer ticked (spec 007 Phase 1)."""

import frappe

from frappe_paystack.api import record_consent
from frappe_paystack.tests import test_customer_emails as base
from frappe_paystack.tests.factories import PaymentLogFactory, cleanup_doc
from frappe_paystack.utils.checkout import card_consent_text

LOG = "Paystack Payment Log"
CONSENT_FIELDS = ["save_card", "recurring_consent", "consent_text", "consent_at", "consent_covers_overdue"]


class TestConsentBox(base.CustomerEmailTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.reference = PaymentLogFactory.create(linked_docname=self.invoice, amount=1000)
        self.addCleanup(cleanup_doc, LOG, self.reference)

    def stored(self) -> frappe._dict:
        return frappe.db.get_value(LOG, self.reference, CONSENT_FIELDS, as_dict=True)

    def test_saving_a_card_needs_the_tick(self):
        with self.assertRaises(frappe.ValidationError):
            record_consent(self.reference, save_card=1, consent=0)

    def test_a_ticked_save_stores_consent_with_the_words_and_the_overdue_cover(self):
        record_consent(self.reference, save_card=1, consent=1)

        stored = self.stored()
        self.assertEqual(stored.recurring_consent, 1)
        self.assertEqual(stored.consent_covers_overdue, 1)
        self.assertIsNotNone(stored.consent_at)
        self.assertIn("overdue", stored.consent_text)
        self.assertEqual(stored.consent_text, card_consent_text(self.stored_company_name()))

    def test_paying_without_saving_the_card_asks_nothing_and_stores_no_consent(self):
        record_consent(self.reference, save_card=0, consent=0)

        stored = self.stored()
        self.assertEqual((stored.save_card, stored.recurring_consent), (0, 0))
        self.assertIsNone(stored.consent_text)

    def test_a_subscription_always_keeps_the_card_and_needs_the_tick(self):
        frappe.db.set_value("Sales Invoice", self.invoice, "subscription", "_Test Subscription")
        with self.assertRaises(frappe.ValidationError):
            record_consent(self.reference, save_card=1, consent=0)

        record_consent(self.reference, save_card=0, consent=1)

        stored = self.stored()
        self.assertEqual(stored.save_card, 1)
        self.assertEqual(stored.consent_covers_overdue, 1)
        self.assertIn("becomes overdue", stored.consent_text)

    def test_the_subscription_wording_ends_with_the_overdue_sentence(self):
        from frappe_paystack.utils.checkout import overdue_consent_text

        self.assertIn("any invoice or order that becomes overdue", overdue_consent_text("Evergro"))

    def stored_company_name(self) -> str:
        return frappe.db.get_value("Company", base.TEST_COMPANY, "company_name") or base.TEST_COMPANY
