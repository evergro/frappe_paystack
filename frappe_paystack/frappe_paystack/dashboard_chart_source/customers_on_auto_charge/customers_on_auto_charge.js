frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["Customers on Auto-Charge"] = {
	method: "frappe_paystack.utils.dashboard.get_auto_charge_chart",
	filters: [],
};
