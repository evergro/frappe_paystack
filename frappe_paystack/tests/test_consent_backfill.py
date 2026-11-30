"""The patch that gives saved cards the recurring consent their payment logs recorded."""

import frappe

from frappe_paystack.patches.v15_0.backfill_authorization_consent import execute
from frappe_paystack.tests.factories import (
    TEST_COMPANY,
    CustomerAuthorizationFactory,
    CustomerFactory,
    PaymentLogFactory,
    SalesInvoiceFactory,
)
from frappe_paystack.tests.test_base import PaystackTestCase

AUTHORIZATION = "Paystack Customer Authorization"
PAYMENT_LOG = "Paystack Payment Log"
CONSENT_TEXT = "You agree to monthly charges."


class TestBackfillAuthorizationConsent(PaystackTestCase):
    def customer_with_card(self, name: str) -> str:
        """Create a customer with one card that carries no consent."""
        CustomerFactory.create(customer_name=name)
        self.addCleanup(CustomerFactory.cleanup, name)
        card = CustomerAuthorizationFactory.create(customer=name, company=TEST_COMPANY)
        self.addCleanup(CustomerAuthorizationFactory.cleanup, card)
        return card

    def saved_log(self, customer: str, consent: bool) -> None:
        """Record a captured payment that saved a card, with or without recurring consent."""
        invoice = SalesInvoiceFactory.create(customer=customer)
        self.addCleanup(SalesInvoiceFactory.cleanup, invoice)
        log = PaymentLogFactory.create(linked_docname=invoice, status="Completed")
        self.addCleanup(PaymentLogFactory.cleanup, log)
        frappe.db.set_value(
            PAYMENT_LOG,
            log,
            {
                "save_card": 1,
                "recurring_consent": 1 if consent else 0,
                "consent_text": CONSENT_TEXT if consent else None,
            },
        )

    def consent_of(self, card: str) -> int:
        return frappe.db.get_value(AUTHORIZATION, card, "recurring_consent")

    def test_a_customer_whose_logs_all_have_consent_gets_it_on_the_card(self) -> None:
        card = self.customer_with_card("_Test Backfill Consented")
        self.saved_log("_Test Backfill Consented", consent=True)

        execute()

        self.assertEqual(self.consent_of(card), 1)
        self.assertEqual(frappe.db.get_value(AUTHORIZATION, card, "consent_text"), CONSENT_TEXT)

    def test_a_card_saved_on_a_one_off_payment_stays_without_consent(self) -> None:
        card = self.customer_with_card("_Test Backfill One Off")
        self.saved_log("_Test Backfill One Off", consent=False)

        execute()

        self.assertEqual(self.consent_of(card), 0)

    def test_a_mixed_history_cannot_tell_the_cards_apart_so_none_is_consented(
        self,
    ) -> None:
        card = self.customer_with_card("_Test Backfill Mixed")
        self.saved_log("_Test Backfill Mixed", consent=True)
        self.saved_log("_Test Backfill Mixed", consent=False)

        execute()

        self.assertEqual(self.consent_of(card), 0)

    def test_a_card_with_no_log_stays_without_consent(self) -> None:
        card = self.customer_with_card("_Test Backfill No Log")

        execute()

        self.assertEqual(self.consent_of(card), 0)

    def test_running_it_twice_changes_nothing(self) -> None:
        card = self.customer_with_card("_Test Backfill Twice")
        self.saved_log("_Test Backfill Twice", consent=True)
        execute()
        first = frappe.db.get_value(AUTHORIZATION, card, ["recurring_consent", "consent_text", "consent_at"])

        execute()

        self.assertEqual(
            frappe.db.get_value(AUTHORIZATION, card, ["recurring_consent", "consent_text", "consent_at"]),
            first,
        )

    def test_a_card_that_already_has_consent_is_never_cleared(self) -> None:
        card = self.customer_with_card("_Test Backfill Keep")
        frappe.db.set_value(AUTHORIZATION, card, "recurring_consent", 1)
        self.saved_log("_Test Backfill Keep", consent=False)

        execute()

        self.assertEqual(self.consent_of(card), 1)
