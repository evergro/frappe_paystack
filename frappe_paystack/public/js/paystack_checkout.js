/**
 * Paystack checkout page.
 *
 * Reads its payload from a JSON script tag.
 */
(function () {
	"use strict";

	const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

	// Gateways set to this mode send the customer to a Paystack-hosted page.
	const HOSTED_MODE = "Hosted";

	const STATUS_TONES = {
		Pending: "pending",
		Processed: "success",
		"Needs Attention": "success",
		Completed: "success",
		Failed: "danger",
	};

	// Every captured status reads as paid to the customer.
	const STATUS_LABELS = {
		Pending: __("Awaiting payment"),
		Processed: __("Payment received"),
		"Needs Attention": __("Payment received"),
		Completed: __("Paid"),
		Failed: __("Payment failed"),
	};

	function readPayload() {
		const node = document.getElementById("paystack-checkout-data");
		if (!node) {
			return null;
		}
		try {
			return JSON.parse(node.textContent);
		} catch (error) {
			console.error("Paystack: could not parse checkout payload", error);
			return null;
		}
	}

	function formatMoney(amount, currency) {
		const value = Number(amount) || 0;
		try {
			return new Intl.NumberFormat(navigator.language || "en", {
				style: "currency",
				currency: currency,
				currencyDisplay: "narrowSymbol",
			}).format(value);
		} catch (error) {
			// Unknown/unsupported ISO code: fall back to a plain grouped number.
			return `${currency || ""} ${new Intl.NumberFormat(
				navigator.language || "en",
				{ minimumFractionDigits: 2, maximumFractionDigits: 2 }
			).format(value)}`.trim();
		}
	}

	const payload = readPayload();
	if (!payload) {
		return;
	}

	// A portal that shows this page in a frame listens for these. Same origin only.
	function tellParent(message) {
		if (!payload.embed || window.parent === window) {
			return;
		}
		window.parent.postMessage(
			Object.assign({ source: "paystack-checkout" }, message),
			window.location.origin
		);
	}

	// The reason Frappe sent with a failed call, e.g. why a card was declined.
	function errorMessage(error, fallback) {
		try {
			const messages = JSON.parse(error.responseJSON._server_messages);
			return JSON.parse(messages[0]).message || fallback;
		} catch (parseError) {
			return (error && error.message) || fallback;
		}
	}

	function reportHeight() {
		tellParent({ type: "height", height: document.documentElement.scrollHeight });
	}

	const app = Vue.createApp({
		delimiters: ["[%", "%]"],

		data() {
			return {
				doc: payload,
				// A logged-in customer pays as themselves, so their login email is the receipt address.
				email: payload.email || payload.owner_email || "",
				emailTouched: false,
				busy: false,
				feedback: { message: "", tone: "info" },
				editing: false,
				details: { mobile: "", address_line1: "", city: "", pincode: "" },
				savingDetails: false,
				detailsError: "",
				// A subscription must keep the card for next month's charge.
				// A card check exists to save the card.
				saveCard: payload.variant === "subscription" || Boolean(payload.card_check),
				// The saved card first, when the logged-in customer has one; else a new card in Paystack's window.
				cardChoice: (payload.saved_cards || []).length ? payload.saved_cards[0].name : "new",
				consent: false,
			};
		},

		mounted() {
			if (!payload.embed || typeof ResizeObserver === "undefined") {
				return;
			}
			new ResizeObserver(reportHeight).observe(document.documentElement);
			reportHeight();
		},

		computed: {
			isSubscription() {
				return this.doc.variant === "subscription";
			},

			// The logged-in customer may fix their details; a guest only types a receipt email when none is known.
			canEdit() {
				return this.canPay && (Boolean(this.doc.is_owner) || this.needsEmail);
			},

			// The box shows whenever a card is kept: a subscription, a card check, or a new card the
			// customer chose to save. Paying with a card already saved asks nothing new.
			showsConsent() {
				return this.isSubscription || Boolean(this.doc.card_check) || (this.saveCard && !this.usesSavedCard);
			},

			usesSavedCard() {
				return this.cardChoice !== "new";
			},

			payLabel() { if (this.doc.authorise) { return __("Pay {0} today", [this.doc.today_text]); } return this.isSubscription ? __("Subscribe") : __("Pay {0}", [formatMoney(this.doc.payment_amount, this.doc.currency)]); },
			heading() {
				if (this.doc.authorise) return __("Secure your Summer Special");
				if (this.doc.card_check) return __("Check your new card");
				return this.isSubscription
					? __("Complete your subscription")
					: __("Complete your payment");
			},

			planBadge() {
				if (!this.isSubscription) return __("One-time payment");
				return this.doc.plan_badge_text || __("Monthly subscription");
			},

			busyLabel() {
				return this.busy ? __("Processing...") : this.payLabel;
			},
			formattedChargeAmount() {
				return formatMoney(this.doc.payment_amount, this.doc.currency);
			},

			formattedOrderTotal() {
				return formatMoney(this.doc.grand_total, this.doc.order_currency);
			},

			showConverted() {
				return this.doc.order_currency !== this.doc.currency;
			},

			exchangeRate() {
				return Number(this.doc.exchange_rate || 1).toFixed(4);
			},

			statusTone() {
				return STATUS_TONES[this.doc.status] || "pending";
			},

			statusLabel() {
				return STATUS_LABELS[this.doc.status] || this.doc.status;
			},

			canPay() {
				return Boolean(this.doc.is_payable);
			},

			needsEmail() {
				return !payload.email && !payload.owner_email;
			},

			isEmailValid() {
				return EMAIL_PATTERN.test(this.email || "");
			},

			canSubmit() {
				return !this.busy && this.isEmailValid && (!this.showsConsent || this.consent);
			},

			closedReason() {
				if (["Processed", "Needs Attention", "Completed"].includes(this.doc.status)) {
					return __("This payment has already been completed. No further action is needed.");
				}
				if (this.doc.is_expired) {
					return __("This payment link has expired. Please request a new one.");
				}
				if (!this.doc.is_payable) {
					return __("The related document is no longer active, so it cannot be paid.");
				}
				return __("This document has been settled and is no longer payable.");
			},
		},

		methods: {
			money(amount) {
				return formatMoney(amount, this.doc.order_currency || this.doc.currency);
			},
			setFeedback(message, tone) {
				this.feedback = { message: message, tone: tone || "info" };
			},
			async startPayment() {
				if (!this.canSubmit) {
					this.emailTouched = true;
					return;
				}

				this.busy = true;
				this.setFeedback("", "info");

				// Re-reads the link server-side.
				const fresh = await this.fetchStatus();
				if (!fresh) {
					this.busy = false;
					return;
				}

				this.doc = Object.assign({}, this.doc, fresh);
				if (!this.doc.is_payable) {
					this.busy = false;
					this.setFeedback(this.closedReason, "warning");
					return;
				}

				// Store what the customer agreed to before the popup opens.
				try {
					await frappe.call({
						method: "frappe_paystack.api.record_consent",
						args: {
							reference: this.doc.reference,
							save_card: this.saveCard && (this.isSubscription || !this.usesSavedCard) ? 1 : 0,
							consent: this.showsConsent && this.consent ? 1 : 0,
						},
					});
				} catch (error) {
					this.busy = false;
					this.setFeedback(
						(error && error.message) || __("We could not save your choices. Please try again."),
						"danger"
					);
					return;
				}

				if (this.usesSavedCard) {
					this.chargeSavedCard();
					return;
				}

				if (this.doc.checkout_mode === HOSTED_MODE) {
					this.openHostedCheckout();
					return;
				}

				const attempt = await this.startAttempt();
				if (!attempt) {
					return;
				}
				if (attempt.paid) {
					this.markPaid();
					return;
				}
				this.openPaystack(attempt.reference);
			},

			// Paystack refuses a reference it has seen, so every popup gets its own. A link Paystack already
			// took is settled by the server instead, and paid.
			startAttempt() {
				return Promise.resolve(
					frappe.call({
						method: "frappe_paystack.api.start_payment_attempt",
						args: { reference: this.doc.reference },
					})
				)
					.then((response) => (response && response.message) || { reference: this.doc.reference })
					.catch((error) => {
						this.busy = false;
						this.setFeedback(
							errorMessage(error, __("We could not start the payment. Please try again.")),
							"danger"
						);
						return null;
					});
			},

			startEditing() {
				const parts = this.doc.billing_address_parts || {};
				this.details = {
					mobile: this.doc.mobile || "",
					address_line1: parts.address_line1 || "",
					city: parts.city || "",
					pincode: parts.pincode || "",
				};
				this.detailsError = "";
				this.editing = true;
			},

			saveDetails() {
				if (!this.doc.is_owner) {
					this.editing = false;
					return;
				}
				this.savingDetails = true;
				this.detailsError = "";
				// A native promise: the website's frappe.call returns a jQuery one, which has no finally().
				return Promise.resolve(
					frappe.call({
						method: "frappe_paystack.api.update_payer_details",
						args: Object.assign({ reference: this.doc.reference, email: this.email }, this.details),
					})
				)
					.then((response) => {
						const saved = (response && response.message) || {};
						this.doc = Object.assign({}, this.doc, saved);
						this.email = saved.email || this.email;
						this.editing = false;
					})
					.catch((error) => {
						this.detailsError = errorMessage(error, __("We could not save your details. Please try again."));
					})
					.finally(() => {
						this.savingDetails = false;
					});
			},

			// The server charges the saved card. No Paystack window opens.
			chargeSavedCard() {
				return Promise.resolve(
					frappe.call({
						method: "frappe_paystack.api.pay_with_saved_card",
						args: { reference: this.doc.reference, authorization: this.cardChoice },
					})
				)
					.then(() => this.confirmThenMarkPaid())
					.catch((error) => {
						this.busy = false;
						this.setFeedback(
							errorMessage(error, __("The payment could not be completed. Please try again.")),
							"danger"
						);
					});
			},

			// Book the payment now instead of waiting for the webhook, then show it paid either way.
			confirmThenMarkPaid() {
				return Promise.resolve(
					frappe.call({
						method: "frappe_paystack.api.confirm_payment_attempt",
						args: { reference: this.doc.reference },
					})
				)
					.catch(() => null)
					.then(() => this.markPaid());
			},

			markPaid() {
				this.busy = false;
				this.doc = Object.assign({}, this.doc, { status: "Processed", is_payable: false });
				this.setFeedback(__("Payment received. Your receipt will arrive by email shortly."), "success");
				tellParent({ type: "result", status: "paid", reference: this.doc.reference });
			},

			fetchStatus() {
				return frappe
					.call("frappe_paystack.api.validate_payment_link", {
						docname: this.doc.reference,
					})
					.then((res) => {
						if (!res.message || !Object.keys(res.message).length) {
							this.setFeedback(__("This payment link is not valid."), "danger");
							return null;
						}
						return res.message;
					})
					.catch(() => {
						this.setFeedback(
							__("We could not reach the server. Please try again."),
							"danger"
						);
						return null;
					});
			},

			openHostedCheckout() {
				const self = this;

				return frappe
					.call("frappe_paystack.api.start_hosted_checkout", {
						reference: this.doc.reference,
						email: this.email,
					})
					.then((res) => {
						if (!res.message) {
							self.busy = false;
							self.setFeedback(
								__("We could not open the payment page. Please try again."),
								"danger"
							);
							return;
						}
						window.location.href = res.message;
					})
					.catch(() => {
						self.busy = false;
						self.setFeedback(
							__("We could not reach the server. Please try again."),
							"danger"
						);
					});
			},

			openPaystack(attemptReference) {
				const self = this;
				const popup = new PaystackPop();

				// The popup fills the frame, so the portal makes the frame fill the screen while it is open.
				tellParent({ type: "overlay", open: true });
				popup.newTransaction({
					key: this.doc.public_key,
					email: this.email,
					// Paystack expects the amount in minor units.
					amount: Math.round(Number(this.doc.payment_amount) * 100),
					currency: this.doc.currency,
					reference: attemptReference || this.doc.reference,
					// The webhook finds the Payment Log through metadata.reference.
					metadata: {
						reference: this.doc.reference,
						email: this.email,
					},
					onSuccess() {
						tellParent({ type: "overlay", open: false });
						self.confirmThenMarkPaid();
					},
					onCancel() {
						tellParent({ type: "overlay", open: false });
						self.busy = false;
						self.setFeedback(__("Payment cancelled. You can try again."), "warning");
					},
					onError(error) {
						tellParent({ type: "overlay", open: false });
						self.busy = false;
						self.setFeedback(
							(error && error.message) ||
							__("The payment could not be completed. Please try again."),
							"danger"
						);
					},
				});

			},
		},
	});

	app.mount("#paystack-checkout");
})();
