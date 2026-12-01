frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["Paystack Collected by Method"] = {
	method: "frappe_paystack.utils.dashboard.get_collected_by_method_chart",
	filters: [],
};
