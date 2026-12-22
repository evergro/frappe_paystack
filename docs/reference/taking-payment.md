---
title: Taking payment
---
## Taking payment

Every route creates a **Paystack Payment Log** and a checkout page at
`/paystack-checkout/<log-name>`.

### Checkout page

The page shows what is being paid, the amount in the charge currency, and the exchange rate
when the document is billed in a different one. The **Pay** button follows **Checkout
Mode**:

- **Inline** opens the Paystack popup over the page.
- **Hosted** redirects to a Paystack hosted checkout URL. The URL is created once and reused.

The link is re-read server side before charging. An expired link, a settled document or a
cancelled one is refused.

**Payment method** lists **Add a new card**, which shows a note instead of card fields: the card
is entered in Paystack's window.

#### For the logged-in customer

When the logged-in user is a contact of the document's customer (ERPNext's
`get_parents_for_user`), the page also:

- lists their usable saved cards first, with the first one selected. **Pay** with a saved card
  calls `pay_with_saved_card`, which charges it on the server with no popup. A guest with the
  link never sees or charges a saved card.
- fills the receipt email with their login email when the customer has none.
- lets them **Edit** email, mobile and billing address. `update_payer_details` saves them to
  the customer's primary Contact and billing Address. A guest can only type a receipt email
  when none is known.

#### A subscription's first invoice

An invoice a Subscription raised may also carry once-off items. The page shows the invoice as due today, then what the Subscription's next invoice will ask and how often ("then R18 028.00 a year"), tags lines **Monthly** (or **Yearly**, by the Subscription's billing interval) or **Once-off**, shows a **Monthly subscription** or **Yearly subscription** badge, and the stored consent names both amounts. The next invoice is priced the way ERPNext will raise it, without saving anything: the Subscription's own `get_items_from_plans` (so an app that overrides the Subscription class prices it its way), the Subscription's discount, the Sales Invoice `before_validate` hooks other apps add (an annual discount, for example), and the invoice's taxes and rounding. It is priced for a full period, without ERPNext's proration by today's date.

#### Payment attempts

Paystack refuses a reference it has seen, so each attempt on a link gets its own:
`start_payment_attempt` checks the last one with Paystack first. Paid is booked as the webhook
would (no second charge), failed or abandoned moves to `<log>-2`, `<log>-3`, and one still
processing is refused. The log name stays in `metadata.reference`. When Paystack reports success
the page calls `confirm_payment_attempt`, which books the payment at once instead of waiting for
the webhook.

#### Card check

`make_card_check_link(customer, company, amount)` opens a checkout that charges a small amount to
prove a new card and always saves it. Its Payment Log is linked to the Customer, the page shows
one **Card check** line, and the payment is booked as an unallocated advance Payment Entry to the
Payment Gateway Account's account (else the Suspense Account). That account must be a ledger,
not a group.

#### Embedded in a portal

`/paystack-checkout/<log-name>?embed=1` drops the website navbar and footer, so a portal can
show the page in a same-origin iframe. The page posts `{source: "paystack-checkout", type}`
messages to its parent: `height` when its height changes, `overlay` (`open: true` or `false`)
around the Paystack popup so the parent can make the frame fill the screen, and `result`
(`status: "paid"`) after a payment. Use Inline mode: a Hosted redirect inside the frame is not
supported.

A portal that has checked the customer owns a document gets its link with
`make_payment_link_for_owner(doc)`, which runs `make_payment_link` as Administrator because
ERPNext only lets staff create a Payment Request.

### Desk buttons

Submitted Sales Invoices, Sales Orders and Dunnings that still owe money get a **Paystack**
button group when the gateway is enabled for the document's company.

| Button | What it does |
|---|---|
| **Pay now** | Creates the link and shows it in a dialog with a QR code, a copy button and an open button. |
| **Email payment link** | Creates the link and opens a pre-filled email to the customer's Email ID. |
| **Partial payment** | Asks for an amount, capped at the outstanding, then opens or emails the link. |
| **Charge saved card** | Charges a card the customer has already used. |

![Paystack button group](../../img/payment_button.png)

Sales Orders and Sales Invoices bill through ERPNext's **Payment Request**. A Dunning gets a
Paystack Payment Log of its own and the app books the Payment Entry directly.

### Webshop and customer portal

The Webshop cart's **Pay** button routes through Paystack with no extra configuration. The
app guards against a double click raising a second request, and hides the **Pay** button on a
portal or Webshop page whose payment is already in flight.

Signed-in customers get **`/my-payments`**: their unpaid invoices with a **Pay Now** button,
their last 20 Paystack payments with a downloadable PDF receipt, and any refunds raised
against them. A customer sees only logs raised against their own documents.

### POS

**Emailed link.** With a **Paystack** tender on the payment screen, the *Request for Payment*
button becomes **Send Payment Link**. It emails the customer a checkout link for the tendered
amount and freezes the till. When the money arrives the tender row is filled in, and POS's
own **Complete Order** is driven if the sale is fully paid. POS writes the ledger on Complete
Order.

**Phone channel.** With the Paystack Mode of Payment typed `Phone`, ERPNext's POS raises a
Payment Request and the gateway initialises a Paystack transaction. The cashier is shown the
resulting `authorization_url` to pass to the customer. The POS screen is released when the
charge settles or fails. Nothing is pushed to the customer's phone.

> **POS setup is manual.** Installing the app creates the **Paystack** Mode of Payment as
> type `General`, and POS payment will not work until it is wired up. Run
> `frappe_paystack.setup.setup_pos_payment_mode(company, suspense_account, channel)` from
> `bench console`, or make the equivalent changes by hand. Nothing in the desk or the
> installer calls it.

### Saved cards

When a card charge settles, Paystack returns a reusable authorization. If it is marked
reusable, is on the `card` channel and carries both a code and a signature, the app stores it
as a **Paystack Customer Authorization** against the customer. The record holds Paystack's
authorization code in an encrypted field, plus brand, bank, last four digits and expiry.

**Charge saved card** lists the customer's usable cards and charges the chosen one. Cards
that are inactive, non-reusable or past their expiry month are not offered. A decline marks
the log `Failed` and reports Paystack's message. A card that needs the customer present is
refused.

Charging a saved card requires the **System Manager** or **Accounts Manager** role.

### Subscriptions

ERPNext's **Subscription** owns the billing calendar and raises the Sales Invoice. Paystack
collects it. Pausing or cancelling the ERPNext Subscription stops the collection.

Tick **Auto Charge Subscription Invoices** and a job at 12:00 site time (after ERPNext has raised the day's invoices) charges each subscriber's newest usable saved card **that has recurring consent** for their outstanding subscription invoices on their due date, not before. A declined charge is retried every day until the look-back window ends (**Collection Look-back (Days)**, 60). An invoice due the day it is raised is charged at noon that day. The default is off, and invoices are collected by hand with **Charge saved card**.

Recurring consent is stored on the saved card (**Paystack Customer Authorization**: `recurring_consent`, `consent_at`, `consent_text`), copied from the Payment Log of the checkout where the customer ticked the recurring-charge box. A card saved on a one-off payment, or by the portal's card check, has none. The customer can still pay with it themselves, but the job never charges it. Consent is only ever added, so a later one-off payment with the same card keeps it. The patch `backfill_authorization_consent` fills in cards saved before the card held consent, only for customers whose card-saving logs all carry consent.

The job skips:

- an invoice no ERPNext Subscription raised,
- an invoice that is paid or being charged through Paystack, or whose pay link was made or used in the last hour (an older unused link does not stop the card),
- an invoice whose due date has not come, or is older than the look-back window,
- a customer with no usable card on file that has recurring consent,
- a customer in a Commercial Customer Group.

It attempts every due invoice, on the `long` queue with a four hour limit. A declined card is recorded against its own invoice and the batch carries on.

Before Paystack is asked for money, the card is recorded on the Pending Payment Log and committed. While it is there, no other run or person can charge the document. When Paystack has not answered after an hour, the next run verifies the reference: a payment is booked, a charge Paystack did not take marks the log **Failed** and is tried again.

### QR codes and print format

The **Paystack Invoice with Payment Link** print format for Sales Invoice prints the invoice,
then a *Pay online* panel with the checkout link and a QR code when the document has an open,
unexpired link.

The same two Jinja helpers are available in your own print formats:

```jinja
{% set link = paystack_payment_link(doc) %}
{% if link %}
  <a href="{{ link }}">{{ link }}</a>
  <img src="{{ paystack_payment_qr(doc) }}">
{% endif %}
```

Both return an empty string when there is no open link.

