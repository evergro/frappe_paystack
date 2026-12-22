import frappe

from frappe_paystack.tests.test_base import BaseTestCase
from frappe_paystack.utils.payer_details import is_same_detail, make_primary_row


class TestPayerDetails(BaseTestCase):
    def test_a_number_typed_the_local_way_is_not_added_again(self):
        contact = frappe.new_doc("Contact")
        contact.append("phone_nos", {"phone": "+27821234567"})
        make_primary_row(
            contact, "phone_nos", "phone", "082 123 4567", "is_primary_mobile_no"
        )
        self.assertEqual(
            [(row.phone, row.is_primary_mobile_no) for row in contact.phone_nos],
            [("+27821234567", 1)],
        )

    def test_another_number_becomes_the_primary_one(self):
        contact = frappe.new_doc("Contact")
        contact.append(
            "phone_nos", {"phone": "+27821234567", "is_primary_mobile_no": 1}
        )
        make_primary_row(
            contact, "phone_nos", "phone", "0831234567", "is_primary_mobile_no"
        )
        self.assertEqual(
            [row.is_primary_mobile_no for row in contact.phone_nos], [0, 1]
        )

    def test_emails_with_the_same_digits_stay_apart(self):
        self.assertFalse(is_same_detail("a@0821234567", "b@0821234567"))
