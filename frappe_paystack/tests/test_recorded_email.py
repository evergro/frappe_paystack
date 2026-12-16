"""An email we send is recorded as a Communication on its document, as staff and Notification emails are."""

import frappe
from frappe.utils.pdf import get_pdf

from frappe_paystack.tests.factories import SalesInvoiceFactory, cleanup_doc
from frappe_paystack.tests.test_base import PaystackTestCase
from frappe_paystack.utils.recorded_email import send_recorded_email

PDF = {"fname": "invoice.pdf", "fcontent": get_pdf("<p>Invoice</p>")}


class TestSendRecordedEmail(PaystackTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.invoice = SalesInvoiceFactory.create(rate=100)
        self.account = frappe.get_doc(
            {
                "doctype": "Email Account",
                "email_account_name": "Test Recorded Email",
                "email_id": "recorded.email@example.com",
                "enable_outgoing": 1,
                "default_outgoing": 1,
                "smtp_server": "localhost",
                "always_use_account_email_id_as_sender": 1,
            }
        ).insert(ignore_permissions=True)
        self.addCleanup(cleanup_doc, "Email Account", self.account.name)

    def send(self, **overrides) -> str:
        values = {
            "recipients": "customer@example.com",
            "subject": "Reminder",
            "message": "<p>Please pay.</p>",
            "reference_doctype": "Sales Invoice",
            "reference_name": self.invoice,
            "attachments": [PDF],
        }
        return send_recorded_email(**{**values, **overrides})

    def test_the_email_is_a_communication_on_the_document(self) -> None:
        name = self.send()
        self.addCleanup(cleanup_doc, "Communication", name)

        communication = frappe.get_doc("Communication", name)
        self.assertEqual(communication.reference_doctype, "Sales Invoice")
        self.assertEqual(communication.reference_name, self.invoice)
        self.assertEqual(communication.sent_or_received, "Sent")
        self.assertEqual(communication.subject, "Reminder")

    def test_the_queued_email_points_at_the_communication(self) -> None:
        name = self.send()
        self.addCleanup(cleanup_doc, "Communication", name)

        queued = frappe.get_all(
            "Email Queue", filters={"communication": name}, pluck="name"
        )
        self.assertEqual(len(queued), 1)

    def test_the_pdf_is_attached_to_the_communication(self) -> None:
        name = self.send()
        self.addCleanup(cleanup_doc, "Communication", name)

        files = frappe.get_all(
            "File",
            filters={"attached_to_doctype": "Communication", "attached_to_name": name},
            pluck="file_name",
        )
        self.assertEqual(files, ["invoice.pdf"])

    def test_a_job_running_as_administrator_sends_from_the_company_address(
        self,
    ) -> None:
        frappe.set_user("Administrator")
        name = self.send()
        self.addCleanup(cleanup_doc, "Communication", name)

        self.assertIn(
            "recorded.email@example.com",
            frappe.db.get_value("Communication", name, "sender"),
        )
