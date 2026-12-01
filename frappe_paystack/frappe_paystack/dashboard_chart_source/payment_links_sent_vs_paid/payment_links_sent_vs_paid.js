frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["Payment Links Sent vs Paid"] = {
	method: "frappe_paystack.utils.dashboard.get_links_sent_vs_paid_chart",
	filters: [],
};
