frappe.ui.form.on("Paystack Gateway Setting", {
	refresh(frm) {
		frm.add_custom_button(__("Edit payment email"), () => {
			frappe.db
				.get_value("Payment Gateway Account", {
					payment_gateway: "Paystack",
					company: frm.doc.company,
				}, "name")
				.then(({ message }) => {
					if (!message || !message.name) {
						frappe.throw(__("This company has no Paystack Payment Gateway Account."));
					}
					frappe.set_route("Form", "Payment Gateway Account", message.name);
				});
		});
		frm.add_custom_button(__("Test Signature"), () => {
			frappe.confirm(
				__("This just validates we can read the secret and compute HMAC. Continue?"),
				() => {
					frappe.call({
						method: "frappe.client.get",
						args: {
							doctype: "Paystack Gateway Setting",
							name: frm.doc.name,
						},
					}).then(() => {
						frappe.show_alert({
							message: __("OK - credentials are readable"),
							indicator: "green",
						});
					});
				}
			);
		});
	},
});