"""What the checkout page shows for each line and for the customer's address."""

import frappe

from frappe_paystack.tests.factories import CustomerFactory, cleanup_doc
from frappe_paystack.tests.test_base import PaystackTestCase
from frappe_paystack.utils.checkout import (
    BILLING_ADDRESS_TYPE,
    address_text,
    order_lines,
)

CUSTOMER = "_Test Paystack Checkout Lines Customer"


class TestCheckoutLines(PaystackTestCase):
    def test_line_shows_the_item_name_only(self):
        """A long item description stays off the page."""
        order = frappe._dict(
            currency="ZAR",
            items=[
                frappe._dict(
                    item_code="LAWN",
                    item_name="Weekly lawn care",
                    description="<ul><li>Mowing</li><li>Edging</li><li>Blowing</li></ul>",
                    qty=1,
                    amount=1400,
                )
            ],
        )

        [line] = order_lines(order)

        self.assertEqual(line["name"], "Weekly lawn care")
        self.assertEqual(line["description"], "")
        self.assertEqual(line["bullets"], [])

    def test_address_includes_the_suburb(self):
        """Address line 2 holds the suburb and is shown when entered."""
        CustomerFactory.create(customer_name=CUSTOMER)
        self.addCleanup(CustomerFactory.cleanup, CUSTOMER)
        address = frappe.get_doc(
            {
                "doctype": "Address",
                "address_title": CUSTOMER,
                "address_type": BILLING_ADDRESS_TYPE,
                "address_line1": "12 Oak Street",
                "address_line2": "Bryanston",
                "city": "Sandton",
                "pincode": "2191",
                "country": frappe.db.get_value("Country", {}, "name"),
                "links": [{"link_doctype": "Customer", "link_name": CUSTOMER}],
            }
        ).insert(ignore_permissions=True)
        self.addCleanup(cleanup_doc, "Address", address.name)

        self.assertEqual(
            address_text(CUSTOMER, BILLING_ADDRESS_TYPE),
            "12 Oak Street, Bryanston, Sandton, 2191",
        )

        address.db_set("address_line2", "")
        self.assertEqual(
            address_text(CUSTOMER, BILLING_ADDRESS_TYPE), "12 Oak Street, Sandton, 2191"
        )
