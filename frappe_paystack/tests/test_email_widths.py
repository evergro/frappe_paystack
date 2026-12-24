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
CELL = re.compile(r"<(t[dh])\b([^>]*)>(.*?)</\1>", re.DOTALL)
# A cell that holds nothing but an amount, a day, a document number or a column heading
UNBREAKABLE = re.compile(
    r"-?\{\{ (paystack_money|paystack_date)\(.*\) \}\}|\{\{ (doc\.name|ref\.reference_name|item\.qty) \}\}"
    r'|Item|Amount|\{\{ _\("(Qty|Amount)"\) \}\}'
)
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

    def test_amounts_numbers_and_headings_stay_on_one_line(self):
        checked = 0
        for path in get_templates():
            for _tag, attributes, inside in CELL.findall(path.read_text()):
                if UNBREAKABLE.fullmatch(inside.strip()) and inside.strip() != "Item":
                    checked += 1
                    with self.subTest(template=path.name, cell=inside.strip()):
                        self.assertIn("white-space: nowrap", attributes)
        self.assertGreater(checked, 20)

    def test_a_document_number_in_a_sentence_stays_on_one_line(self):
        number = re.compile(r"\{\{ (doc\.name|invoice\.name|name|reminder\.replaces) \}\}")
        for path in get_templates():
            for line in path.read_text().splitlines():
                if re.search(r"<p[ >]", line):
                    for match in number.finditer(line):
                        with self.subTest(template=path.name, line=line.strip()[:80]):
                            before = line[: match.start()]
                            self.assertTrue(before.endswith('<span style="white-space: nowrap;">'))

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
