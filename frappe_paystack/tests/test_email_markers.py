"""Every email body carries its own Evergro header and footer, or neither, so the portal never wraps it twice."""

from pathlib import Path

import frappe

from frappe_paystack.tests.test_base import PaystackTestCase

HEADER = ("Logo Landscape White.png", "Logo%20Landscape%20White.png")
FOOTER = "@evergrolandscapers"


def has_header(text: str) -> bool:
    return any(marker in text for marker in HEADER)


class TestEmailMarkers(PaystackTestCase):
    def test_each_template_has_both_markers_or_neither(self):
        folder = Path(frappe.get_app_path("frappe_paystack", "templates"))
        templates = [*(folder / "emails").glob("*.html"), *(folder / "reminders").glob("*.html")]
        self.assertTrue(templates)
        for path in templates:
            text = path.read_text()
            if "{% extends" in text:
                continue  # takes both from its layout, which is checked itself
            with self.subTest(template=path.name):
                self.assertEqual(has_header(text), FOOTER in text)
