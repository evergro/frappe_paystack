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

	it("says a link the server does not know is not valid", async () => {
		const app = mount({ reference: "" });
		replies[VALIDATE] = {};

		await app.startPayment();
		await flush();

		expect(recorded.paystack).toBeNull();
		expect(app.feedback.message).toBe("This payment link is not valid.");
		expect(app.feedback.tone).toBe("danger");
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

	it("says a document that cannot be paid is no longer active", () => {
		const app = mount({ is_payable: false });

		expect(app.closedReason).toMatch(/no longer active/i);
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
		await recorded.paystack.onSuccess();
		await flush();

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

		const requests = globalThis.frappe.call.mock.calls.map(([request]) => request);
		expect(requests).toContainEqual({ method: SAVED, args: { reference: "PSLOG-1", authorization: "CARD-1" } });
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

describe("editing details", () => {
	const DETAILS = "frappe_paystack.api.update_payer_details";
	const owner = {
		is_owner: 1,
		email: "old@example.com",
		mobile: "0820000000",
		billing_address: "1 Old Road, Pretoria, 0001",
		billing_address_parts: { address_line1: "1 Old Road", city: "Pretoria", pincode: "0001" },
	};

	beforeEach(() => {
		install_web_globals();
	});

	it("lets the logged-in customer change email, mobile and billing address, and shows what was saved", async () => {
		const app = mount(owner);
		replies[DETAILS] = {
			email: "new@example.com",
			mobile: "0831111111",
			billing_address: "2 New Street, Johannesburg, 2193",
			billing_address_parts: { address_line1: "2 New Street", city: "Johannesburg", pincode: "2193" },
		};

		expect(app.canEdit).toBe(true);
		app.startEditing();
		expect(app.details).toEqual({ mobile: "0820000000", address_line1: "1 Old Road", city: "Pretoria", pincode: "0001" });
		app.email = "new@example.com";
		app.details = { mobile: "0831111111", address_line1: "2 New Street", city: "Johannesburg", pincode: "2193" };
		await app.saveDetails();

		const [request] = globalThis.frappe.call.mock.calls.at(-1);
		expect(request).toEqual({
			method: DETAILS,
			args: { reference: "PSLOG-1", email: "new@example.com", mobile: "0831111111", address_line1: "2 New Street", city: "Johannesburg", pincode: "2193" },
		});
		expect(app.editing).toBe(false);
		expect(app.doc.billing_address).toBe("2 New Street, Johannesburg, 2193");
		expect(app.email).toBe("new@example.com");
	});

	it("keeps the form open with the reason when saving fails", async () => {
		const app = mount(owner);
		rejections[DETAILS] = new Error("Enter your street address and city.");

		app.startEditing();
		await app.saveDetails();

		expect(app.editing).toBe(true);
		expect(app.detailsError).toBe("Enter your street address and city.");
		expect(app.savingDetails).toBe(false);
	});

	it("a guest with an email on file cannot edit, and one without only types an email", async () => {
		expect(mount().canEdit).toBe(false);

		const app = mount({ email: "" });
		expect(app.canEdit).toBe(true);
		app.startEditing();
		await app.saveDetails();
		expect(globalThis.frappe.call).not.toHaveBeenCalledWith(expect.objectContaining({ method: DETAILS }));
		expect(app.editing).toBe(false);
	});
});

describe("one Paystack reference per attempt", () => {
	const ATTEMPT = "frappe_paystack.api.start_payment_attempt";

	beforeEach(() => {
		install_web_globals();
	});

	it("opens the popup with the attempt's reference and keeps the log in the metadata", async () => {
		const app = mount();
		replies[ATTEMPT] = { reference: "PSLOG-1-2" };

		await app.startPayment();
		await flush();

		expect(recorded.paystack.reference).toBe("PSLOG-1-2");
		expect(recorded.paystack.metadata.reference).toBe("PSLOG-1");
	});

	it("shows the payment as received, with no popup, when Paystack already took this link", async () => {
		const app = mount();
		replies[ATTEMPT] = { paid: 1 };

		await app.startPayment();
		await flush();

		expect(recorded.paystack).toBeNull();
		expect(app.doc.status).toBe("Processed");
	});

	it("says why when a payment is still being processed", async () => {
		const app = mount();
		rejections[ATTEMPT] = new Error("A payment for this is still being processed. Try again in a few minutes.");

		await app.startPayment();
		await flush();

		expect(recorded.paystack).toBeNull();
		expect(app.feedback.message).toMatch(/still being processed/);
		expect(app.busy).toBe(false);
	});
});

describe("a card check and booking at once", () => {
	const CONFIRM = "frappe_paystack.api.confirm_payment_attempt";

	beforeEach(() => {
		install_web_globals();
	});

	it("saves the card, offers no saved card, and says it is a card check", () => {
		const app = mount({ card_check: 1, saved_cards: [] });

		expect(app.saveCard).toBe(true);
		expect(app.cardChoice).toBe("new");
		expect(app.heading).toBe("Check your new card");
	});

	it("asks the server to book the payment when Paystack reports success, then shows it paid", async () => {
		const app = mount();
		replies[CONFIRM] = { paid: 1 };

		await app.startPayment();
		await flush();
		await recorded.paystack.onSuccess();
		await flush();

		const confirms = globalThis.frappe.call.mock.calls.filter(([request]) => request && request.method === CONFIRM);
		expect(confirms).toHaveLength(1);
		expect(app.doc.status).toBe("Processed");
	});

	it("still shows it paid when booking at once fails, because the webhook books it later", async () => {
		const app = mount();
		rejections[CONFIRM] = new Error("offline");

		await app.startPayment();
		await flush();
		await recorded.paystack.onSuccess();
		await flush();

		expect(app.doc.status).toBe("Processed");
	});
});

describe("the consent box", () => {
	beforeEach(() => {
		install_web_globals();
	});

	it("shows and is required for a card check", () => {
		const app = mount({ card_check: 1, saved_cards: [] });

		expect(app.showsConsent).toBe(true);
		expect(app.consent).toBe(false);
		expect(app.canSubmit).toBe(false);
	});

	it("shows for a subscription and lets Pay through once ticked", () => {
		const app = mount({ variant: "subscription" });

		expect(app.showsConsent).toBe(true);
		app.consent = true;
		expect(app.canSubmit).toBe(true);
	});

	it("shows on a one-off payment only when a new card is to be saved", () => {
		const app = mount({ saved_cards: [] });

		expect(app.showsConsent).toBe(false);
		expect(app.canSubmit).toBe(true);

		app.saveCard = true;
		expect(app.showsConsent).toBe(true);
		expect(app.canSubmit).toBe(false);
		app.consent = true;
		expect(app.canSubmit).toBe(true);
	});

	it("asks nothing when paying with a card that is already saved", () => {
		const app = mount({ saved_cards: [{ name: "AUTH-1" }] });
		app.saveCard = true;

		expect(app.usesSavedCard).toBe(true);
		expect(app.showsConsent).toBe(false);
		expect(app.canSubmit).toBe(true);
	});
});
