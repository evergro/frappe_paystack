"""The checkout page carries a real CSRF token for a logged-in customer."""

import importlib

import frappe

from frappe_paystack.tests.test_base import PaystackTestCase

checkout_page = importlib.import_module("frappe_paystack.www.paystack-checkout.index")


class TestCheckoutCsrfToken(PaystackTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.addCleanup(frappe.set_user, frappe.session.user)
        self.addCleanup(setattr, frappe.local, "form_dict", frappe.local.form_dict)
        frappe.local.form_dict = frappe._dict()

    def render_with_fresh_session(self, user: str):
        frappe.set_user(user)
        frappe.local.session.data = frappe._dict(csrf_token=None)
        checkout_page.get_context(frappe._dict())
        return frappe.local.session.data.csrf_token

    def test_logged_in_customer_gets_a_token(self):
        """A fresh login has no token; the page makes one so it never embeds "None"."""
        self.assertTrue(self.render_with_fresh_session("Administrator"))

    def test_guest_gets_no_token(self):
        """A guest's POST is not checked, so the page leaves the guest session alone."""
        self.assertIsNone(self.render_with_fresh_session("Guest"))
