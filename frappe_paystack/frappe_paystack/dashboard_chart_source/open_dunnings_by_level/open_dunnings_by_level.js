frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["Open Dunnings by Level"] = {
	method: "frappe_paystack.utils.dashboard.get_open_dunnings_chart",
	filters: [],
};
