"""The customer emails fit a phone: nothing is wider than 320px, and the desktop gutters shrink there."""

import re
from pathlib import Path

import frappe

from frappe_paystack.tests.test_base import PaystackTestCase

WIDEST = 320
# `max-width` only limits, so it is not matched
FIXED_WIDTH = re.compile(r'(?<![-\w])(?:min-)?width(?::\s*|=")(\d+)(?:px)?\b')
SIDE_PADDING = re.compile(r"(?<![-\w])padding:\s*\d+(?:px)?\s+(\d+)px")
TAG = re.compile(r"<(?:td|div)\b[^>]*>")
PHONE_STYLE = "frappe_paystack/templates/emails/phone.html"


def get_templates() -> list[Path]:
    folder = Path(frappe.get_app_path("frappe_paystack", "templates"))
    return [*(folder / "emails").glob("*.html"), *(folder / "reminders").glob("*.html")]


class TestEmailWidths(PaystackTestCase):
    def test_no_fixed_width_is_wider_than_a_phone(self):
        for path in get_templates():
            with self.subTest(template=path.name):
                widths = [int(width) for width in FIXED_WIDTH.findall(path.read_text())]
                self.assertLessEqual(max(widths, default=0), WIDEST)

    def test_every_wide_gutter_shrinks_on_a_phone(self):
        for path in get_templates():
            for tag in TAG.findall(path.read_text()):
                padding = SIDE_PADDING.search(tag)
                if padding and int(padding.group(1)) >= 30:
                    with self.subTest(template=path.name, tag=tag):
                        self.assertIn("paystack-gutter", tag)

    def test_each_email_with_a_gutter_carries_the_phone_style(self):
        for path in get_templates():
            text = path.read_text()
            # A part of another email, such as the pay box, has no table of its own around it
            if "paystack-gutter" in text and 'align="center"' in text:
                with self.subTest(template=path.name):
                    self.assertIn(PHONE_STYLE, text)
