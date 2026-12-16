"""The backfill gives a card the consent its customer's newest card-saving payment recorded."""

import frappe

from frappe_paystack.frappe_paystack.doctype.paystack_customer_authorization import (
    paystack_customer_authorization as authorizations,
)
from frappe_paystack.tests.factories import PaymentLogFactory, SalesInvoiceFactory
from frappe_paystack.tests.test_saved_cards import (
    AUTHORIZATION_DOCTYPE,
    PAYMENT_LOG,
    SavedCardTestCase,
)
from frappe_paystack.utils.authorization_consent import backfill_consent

CONSENT_TEXT = "You agree to monthly charges."


class TestBackfillConsent(SavedCardTestCase):
    """One customer, one invoice, two card-saving payments."""

    def setUp(self) -> None:
        super().setUp()
        self.invoice = SalesInvoiceFactory.create(rate=1000)
        self.customer = frappe.db.get_value("Sales Invoice", self.invoice, "customer")
        self.card = self.track_authorization(
            authorizations.store_authorization(
                customer=self.customer,
                company=frappe.db.get_value("Sales Invoice", self.invoice, "company"),
                email="saved.card@example.com",
                authorization={
                    "authorization_code": "AUTH_backfill",
                    "signature": "SIG_backfill",
                    "channel": "card",
                    "reusable": True,
                },
            )
        )

    def save_card_log(self, created: str, consent: int) -> str:
        """Add a captured card-saving log for the invoice, created at a set time."""
        name = PaymentLogFactory.create(linked_docname=self.invoice, status="Completed")
        self.addCleanup(PaymentLogFactory.cleanup, name)
        values = {"save_card": 1, "recurring_consent": consent, "creation": created}
        if consent:
            values.update({"consent_at": created, "consent_text": CONSENT_TEXT})
        frappe.db.set_value(PAYMENT_LOG, name, values, update_modified=False)
        return name

    def card_consent(self) -> int:
        return frappe.db.get_value(
            AUTHORIZATION_DOCTYPE, self.card, "recurring_consent"
        )

    def test_a_later_tick_outvotes_an_earlier_log_without_one(self) -> None:
        """The customer saved a card with no tick, then ticked on the payment that saved it again."""
        self.save_card_log("2026-11-30 12:00:00", consent=0)
        self.save_card_log("2026-12-03 12:00:00", consent=1)

        backfill_consent()

        self.assertEqual(self.card_consent(), 1)
        self.assertEqual(
            frappe.db.get_value(AUTHORIZATION_DOCTYPE, self.card, "consent_text"),
            CONSENT_TEXT,
        )

    def test_a_later_log_without_a_tick_leaves_the_card_without_consent(self) -> None:
        self.save_card_log("2026-11-30 12:00:00", consent=1)
        self.save_card_log("2026-12-03 12:00:00", consent=0)

        backfill_consent()

        self.assertEqual(self.card_consent(), 0)

    def test_a_deactivated_card_is_not_consented(self) -> None:
        self.save_card_log("2026-12-03 12:00:00", consent=1)
        frappe.db.set_value(AUTHORIZATION_DOCTYPE, self.card, "active", 0)

        backfill_consent()

        self.assertEqual(self.card_consent(), 0)

    def test_running_it_twice_changes_nothing(self) -> None:
        self.save_card_log("2026-12-03 12:00:00", consent=1)

        backfill_consent()

        self.assertEqual(backfill_consent()["consented"], 0)
