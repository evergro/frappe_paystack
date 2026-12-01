frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["Overdue by Age"] = {
	method: "frappe_paystack.utils.dashboard.get_overdue_by_age_chart",
	filters: [],
};
