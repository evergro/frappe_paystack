"""Customer emails: no emoji, and only the emails that carry a PDF say so (spec 061, Decisions 35 and 37)."""

import re
from pathlib import Path

import frappe

from frappe_paystack.tests.test_base import BaseTestCase

TEMPLATES = Path(frappe.get_app_path("frappe_paystack", "templates", "emails"))
SETUP = Path(frappe.get_app_path("frappe_paystack", "setup.py"))


class TestMessagePolicy(BaseTestCase):
    def test_no_email_template_has_an_emoji_or_an_emoji_entity(self):
        for path in TEMPLATES.glob("*.html"):
            text = path.read_text()
            self.assertIsNone(re.search(r"&#\d{4,6};", text), path.name)
            self.assertTrue(
                all(ord(character) < 0x2190 for character in text), path.name
            )

    def test_the_receipt_subject_has_no_emoji_and_the_receipt_keeps_its_pdf(self):
        text = SETUP.read_text()
        self.assertNotIn("✅", text)
        self.assertIn('"attach_print": 1', text)

    def test_the_pdf_note_is_only_shown_when_the_email_has_the_pdf(self):
        layout = (TEMPLATES / "invoice_layout.html").read_text()
        self.assertIn("{% if has_pdf %}", layout)
