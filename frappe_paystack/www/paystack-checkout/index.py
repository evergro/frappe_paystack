import json
import os

import frappe
from frappe import _

PAYMENT_LOG = "Paystack Payment Log"

# Escapes for the characters that close the script element the payload sits in.
SCRIPT_ESCAPES = (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026"))

no_cache = 1


def script_payload(data: dict) -> str:
    """Return data as JSON whose text cannot close the script tag holding it."""
    payload = json.dumps(data)

    for character, escape in SCRIPT_ESCAPES:
        payload = payload.replace(character, escape)

    return payload


def asset_version(path: str) -> str:
    """
    Return when a public file last changed, for its URL.

    Assets are cached for hours, so a changed script needs a new URL or browsers
    keep running the old one against the new page.
    """
    return str(int(os.path.getmtime(frappe.get_app_path("frappe_paystack", "public", path))))


def get_context(context: dict) -> dict:
    """
    Build the checkout page context for a payment log reference.

    An unknown reference yields a context with no doc and a null payload.
    """
    context.no_cache = 1
    # Frappe embeds the session's token as it stands. A fresh login has none yet, so the page would
    # carry "None", and its next POST fails once another page (the portal) creates the token.
    if frappe.session.user != "Guest":
        frappe.sessions.get_csrf_token()
    context.script_version = asset_version("js/paystack_checkout.js")
    context.style_version = asset_version("css/paystack_checkout.css")
    context.title = _("Complete Payment")
    context.reference = None
    context.doc = None
    # A portal shows the page in a frame: no website navbar or footer, and it reports its height.
    context.embed = bool(frappe.form_dict.embed)
    # Serialised separately so the template's <script> block embeds JSON.
    context.payload = "null"

    reference = frappe.form_dict.reference
    if not reference or not frappe.db.exists(PAYMENT_LOG, reference):
        return context

    doc = frappe.get_doc(PAYMENT_LOG, reference)
    data = doc.get_public_data()
    data["embed"] = context.embed

    context.reference = reference
    context.doc = data
    context.payload = script_payload(data)

    return context
