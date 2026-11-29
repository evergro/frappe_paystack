import frappe

no_cache = 1


def get_context(context):
    context.maps_key = frappe.conf.get("google_maps_api_key") or ""
    context.csrf_token = frappe.sessions.get_csrf_token()
    context.src = (frappe.form_dict.get("src") or "web")[:20]
    context.no_breadcrumbs = 1
