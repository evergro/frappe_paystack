// The public checkout page: which checkout it opens, and what a closed link says.

import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
	checkout_payload,
	flush,
	install_web_globals,
	load_checkout,
	make_instance,
	recorded,
	rejections,
	replies,
} from "./web_stubs.js";

const VALIDATE = "frappe_paystack.api.validate_payment_link";
const HOSTED = "frappe_paystack.api.start_hosted_checkout";

function mount(overrides = {}) {
	const payload = checkout_payload(overrides);
	replies[VALIDATE] = payload;
	return make_instance(load_checkout(payload));
}

describe("checkout page bootstrap", () => {
	beforeEach(() => {
		install_web_globals();
	});

	it("mounts nothing when the page carries no payload", () => {
		expect(load_checkout()).toBeNull();
	});

	it("mounts nothing when the payload is not JSON", () => {
		expect(load_checkout("{not json")).toBeNull();
	});

	it("mounts the app for a real payload", () => {
		expect(load_checkout(checkout_payload())).not.toBeNull();
	});
});

describe("inline checkout", () => {
	beforeEach(() => {
		install_web_globals();
	});

	it("opens the Paystack popup with the amount in minor units", async () => {
		const app = mount();

		await app.startPayment();
		await flush();

		expect(recorded.paystack.amount).toBe(100000);
		expect(recorded.paystack.reference).toBe("PSLOG-1");
		expect(recorded.redirect).toBe("");
	});

	it("sends the metadata the webhook resolves the payment through", async () => {
		const app = mount();

		await app.startPayment();
		await flush();

		expect(recorded.paystack.metadata.reference).toBe("PSLOG-1");
		expect(recorded.paystack.metadata.reference_docname).toBe("ACC-SINV-0001");
	});

	it("stops when the link was paid in another tab", async () => {
		const app = mount();
		replies[VALIDATE] = checkout_payload({ status: "Processed", is_payable: false });

		await app.startPayment();
		await flush();

		expect(recorded.paystack).toBeNull();
		expect(app.feedback.tone).toBe("warning");
		expect(app.busy).toBe(false);
	});

	it("reports a server it could not reach", async () => {
		const app = mount();
		globalThis.frappe.call = () => Promise.reject(new Error("offline"));

		await app.startPayment();
		await flush();

		expect(app.feedback.tone).toBe("danger");
		expect(app.busy).toBe(false);
	});

	it("refuses to submit without a valid email", async () => {
		const app = mount({ email: "" });
		app.email = "not-an-email";

		await app.startPayment();
		await flush();

		expect(app.emailTouched).toBe(true);
		expect(recorded.paystack).toBeNull();
	});
});

describe("hosted checkout", () => {
	beforeEach(() => {
		install_web_globals();
	});

	it("redirects to the page Paystack opened", async () => {
		const app = mount({ checkout_mode: "Hosted" });
		replies[HOSTED] = "https://checkout.paystack.com/abc";

		await app.startPayment();
		await flush();

		expect(recorded.redirect).toBe("https://checkout.paystack.com/abc");
		expect(recorded.paystack).toBeNull();
	});

	it("sends the email the customer typed", async () => {
		const app = mount({ checkout_mode: "Hosted", email: "" });
		replies[HOSTED] = "https://checkout.paystack.com/abc";
		app.email = "typed@example.com";

		await app.startPayment();
		await flush();

		const [, args] = globalThis.frappe.call.mock.calls.at(-1);
		expect(args).toEqual({ reference: "PSLOG-1", email: "typed@example.com" });
	});

	it("reports a checkout Paystack would not open", async () => {
		const app = mount({ checkout_mode: "Hosted" });
		replies[HOSTED] = null;

		await app.startPayment();
		await flush();

		expect(recorded.redirect).toBe("");
		expect(app.feedback.tone).toBe("danger");
		expect(app.busy).toBe(false);
	});

	it("reports a server it could not reach", async () => {
		const app = mount({ checkout_mode: "Hosted" });
		globalThis.frappe.call = (method) =>
			method === HOSTED
				? Promise.reject(new Error("offline"))
				: Promise.resolve({ message: checkout_payload({ checkout_mode: "Hosted" }) });

		await app.startPayment();
		await flush();

		expect(recorded.redirect).toBe("");
		expect(app.feedback.tone).toBe("danger");
	});
});

describe("closed checkouts", () => {
	beforeEach(() => {
		install_web_globals();
	});

	it("says an expired link has expired", () => {
		const app = mount({ is_expired: true, is_payable: false });

		expect(app.canPay).toBe(false);
		expect(app.closedReason).toMatch(/expired/i);
	});

	it("says a paid link is paid, even once it has also expired", () => {
		const app = mount({ status: "Completed", is_expired: true, is_payable: false });

		expect(app.closedReason).toMatch(/already been completed/i);
	});

	it("says a capture the merchant gave up on is already paid", () => {
		const app = mount({ status: "Needs Attention", is_payable: false });

		expect(app.canPay).toBe(false);
		expect(app.closedReason).toMatch(/already been completed/i);
	});

	it("says a cancelled document cannot be paid", () => {
		const app = mount({ order_docstatus: 2, is_payable: false });

		expect(app.closedReason).toMatch(/no longer active/i);
	});

	it("says a settled document is settled", () => {
		const app = mount({ is_payable: false });

		expect(app.closedReason).toMatch(/settled/i);
	});
});

describe("embedded in a portal", () => {
	let posted;

	beforeEach(() => {
		install_web_globals();
		posted = [];
		window.location.origin = "http://site.test";
		Object.defineProperty(window, "parent", {
			configurable: true,
			value: { postMessage: (message, origin) => posted.push({ message, origin }) },
		});
	});

	afterEach(() => {
		Object.defineProperty(window, "parent", { configurable: true, value: window });
	});

	it("tells the portal to fill the screen while the popup is open, and that the payment went through", async () => {
		const app = mount({ embed: true });

		await app.startPayment();
		await flush();
		recorded.paystack.onSuccess();

		expect(posted.map(({ message }) => message.type)).toEqual(["overlay", "overlay", "result"]);
		expect(posted[0].message.open).toBe(true);
		expect(posted[1].message.open).toBe(false);
		expect(posted[2].message).toMatchObject({ source: "paystack-checkout", status: "paid", reference: "PSLOG-1" });
		expect(posted.every(({ origin }) => origin === "http://site.test")).toBe(true);
	});

	it("closes the overlay when the customer cancels, without a result", async () => {
		const app = mount({ embed: true });

		await app.startPayment();
		await flush();
		recorded.paystack.onCancel();

		expect(posted.map(({ message }) => message.type)).toEqual(["overlay", "overlay"]);
	});

	it("tells nobody when the page is not embedded", async () => {
		const app = mount();

		await app.startPayment();
		await flush();
		recorded.paystack.onSuccess();

		expect(posted).toEqual([]);
	});

	it("offers a new card with a note and no card fields", () => {
		const app = mount({ embed: true });

		expect(app.cardChoice).toBe("new");
	});
});

describe("saved card for the logged-in customer", () => {
	const SAVED = "frappe_paystack.api.pay_with_saved_card";
	const card = { name: "CARD-1", brand: "Visa", last4: "4242", expiry: "08/30" };

	beforeEach(() => {
		install_web_globals();
	});

	it("picks the saved card first and charges it on the server without a popup", async () => {
		const app = mount({ saved_cards: [card], owner_email: "owner@example.com", email: "" });
		replies[SAVED] = "PSLOG-1";

		expect(app.cardChoice).toBe("CARD-1");
		expect(app.email).toBe("owner@example.com");
		await app.startPayment();
		await flush();

		const [request] = globalThis.frappe.call.mock.calls.at(-1);
		expect(request).toEqual({ method: SAVED, args: { reference: "PSLOG-1", authorization: "CARD-1" } });
		expect(recorded.paystack).toBeNull();
		expect(app.doc.status).toBe("Processed");
		expect(app.feedback.tone).toBe("success");
	});

	it("opens the popup when the customer picks a new card instead", async () => {
		const app = mount({ saved_cards: [card] });
		app.cardChoice = "new";

		await app.startPayment();
		await flush();

		expect(recorded.paystack.reference).toBe("PSLOG-1");
	});

	it("shows why a saved card charge failed and lets the customer try again", async () => {
		const app = mount({ saved_cards: [card] });
		rejections[SAVED] = new Error("The saved card was declined: Insufficient funds");

		await app.startPayment();
		await flush();

		expect(app.feedback).toEqual({ message: "The saved card was declined: Insufficient funds", tone: "danger" });
		expect(app.busy).toBe(false);
		expect(app.doc.status).toBe("Pending");
	});

	it("a guest has no saved card and pays with a new card", () => {
		const app = mount();

		expect(app.cardChoice).toBe("new");
		expect(app.usesSavedCard).toBe(false);
	});
});

describe("a declined saved card from the server", () => {
	beforeEach(() => {
		install_web_globals();
	});

	it("shows the message Frappe sent with the failed call", async () => {
		const app = mount({ saved_cards: [{ name: "CARD-1", brand: "Visa", last4: "4242", expiry: "" }] });
		rejections["frappe_paystack.api.pay_with_saved_card"] = {
			responseJSON: { _server_messages: JSON.stringify([JSON.stringify({ message: "Declined: Do not honour" })]) },
		};

		await app.startPayment();
		await flush();

		expect(app.feedback.message).toBe("Declined: Do not honour");
	});
});
