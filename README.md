# Frappe Paystack

Frappe Paystack is a payment gateway app for Frappe and ERPNext. It collects payments
through [Paystack](https://paystack.com) and books the resulting Payment Entries, refunds
and payouts into the ledger.

The app registers Paystack as a standard **Payment Gateway** through the `payments` app. It
is available wherever ERPNext already offers a gateway, and adds its own buttons to the desk,
the POS screen and the invoice print format.

![Checkout page](img/payment_page.png)

## Features

- Take payment for a Sales Invoice, Sales Order, POS Invoice or Dunning, in full or in part.
- Send the customer a checkout link by email, or print it on the invoice as a QR code they scan
  to pay.
- Pay in a Paystack popup over your own page, or on a hosted Paystack page.
- Customers shop and pay from the webshop, and a paid order is invoiced automatically.
- Customers see their payments and refunds, and download PDF receipts, at `/my-payments`.
- Collect at the POS by emailed link or on the Phone channel.
- Bill a card the customer has already paid with, without asking them to check out again.
- Collect ERPNext Subscription invoices automatically.
- Remind a customer about an overdue invoice three times, with a late fee on the third and a Service Paused tag after 14 days.
- Refund in full or in part, by hand or automatically when a Credit Note is issued.
- Record Paystack payouts against your bank, fee and suspense accounts, so what reaches your
  account matches what is in your books.
- Check every recent payment against Paystack daily and flag anything that disagrees.
- A payment Paystack took but your books have not recorded is retried until it is recorded.
- A document with a payment in progress cannot be paid a second time.
- Five reports, a monitoring workspace and a reconciliation page.
- Per company gateways, keys and accounts.

## Guides

Task by task guides for staff and new developers are in [docs/](docs/index.md):

- [Take a payment and send the pay link](docs/guides/take-a-payment.md)
- [Saved cards and recurring consent](docs/guides/saved-cards-and-recurring-consent.md)
- [Auto-charge on the due date](docs/guides/auto-charge-on-the-due-date.md)
- [Find lost payments with reconciliation](docs/guides/find-lost-payments-with-reconciliation.md)
- [Clean up unpaid payment links](docs/guides/clean-up-unpaid-payment-links.md)
- [Subscription status after a payment](docs/guides/subscription-status-after-payment.md)
- [Customer emails and the payment message](docs/guides/customer-emails-and-the-payment-message.md)
- [Payment reminders and Service Paused](docs/guides/payment-reminders-and-service-pause.md)
- [Read the Paystack Dashboard](docs/guides/read-the-paystack-dashboard.md)
- [Pay from the portal](docs/guides/pay-from-the-portal.md)

## Requirements

| | |
|---|---|
| Frappe | `>= 15.0.0` |
| ERPNext | `>= 15.0.0` |
| Payments | the `payments` app |
| Python | `>= 3.10, < 3.15` |

Supported charge currencies are **NGN**, **USD**, **GHS**, **ZAR** and **KES**.

## Install

```bash
bench get-app frappe_paystack https://github.com/mymi14s/frappe_paystack
bench --site your-site install-app frappe_paystack
bench --site your-site migrate
```

Installing creates the **Paystack** Mode of Payment, registers **Paystack** as a Payment
Gateway, and builds the number cards and charts of the **Paystack Dashboard** workspace.

## Configure

Open **Paystack Gateway Setting** and create one record per company. Only one enabled
gateway per company is allowed.

![Gateway setting](img/gateway.png)

| Field | Notes |
|---|---|
| **Gateway Name** | Names the record. |
| **Public Key**, **Secret Key** | From the [Paystack dashboard](https://dashboard.paystack.com/#/settings/developers). Validated against **Test Mode** on save. |
| **Webhook Secret** | Optional. Leave blank to verify webhooks with the secret key. |
| **Enabled** | Registers the gateway and creates its Payment Gateway Account. |
| **Test Mode** | Declares which key pair is in use. |
| **Company** | The company this gateway collects for. |
| **Currency** | Must equal the company's default currency. |
| **Suspense Account** | Required. Every capture is booked here at the gross amount. |
| **Mode of Payment** | Required. Put on each Payment Entry the app books. |
| **Checkout Mode** | `Inline` or `Hosted`. Defaults to `Inline`. |
| **Payment Link Validity (Hours)** | How long a checkout link accepts payment. `0`, the default, never expires. |
| **Allowed Webhook IPs** | One address or CIDR range per line, or comma separated. Empty accepts any source. |
| **Auto Refund on Credit Note** | See [Refunds](#refunds). |
| **Settlement Bank Account**, **Paystack Fee Account** | See [Settlement and fees](#settlement-and-fees). |
| **Auto Charge Subscription Invoices** | See [Subscriptions](#subscriptions). |
| **Commercial Customer Groups** | See [Commercial customers](#commercial-customers). |

A minimal working setup:

```
Gateway Name ........ Paystack NGN
Company ............. Acme Trading Ltd
Currency ............ NGN
Public Key .......... pk_test_xxxxxxxxxxxxxxxxxxxx
Secret Key .......... sk_test_xxxxxxxxxxxxxxxxxxxx
Test Mode ........... yes
Suspense Account .... Paystack Suspense - ATL
Mode of Payment ..... Paystack
Checkout Mode ....... Inline
Enabled ............. yes
```

Add **Settlement Bank Account** and **Paystack Fee Account** to have payouts booked.

### Webhook

In the Paystack dashboard, set the webhook URL to:

```
https://your-site.com/api/method/frappe_paystack.api.paystack_webhook
```

Send at least `charge.success`, `charge.failed`, `refund.processed` and `refund.failed`.
Add `settlement.success` to have payouts booked.

Paystack's sending addresses can be pasted into **Allowed Webhook IPs**, one per line:

```
52.31.139.75
52.49.173.169
52.214.14.220
```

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

![Paystack button group](img/payment_button.png)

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

Tick **Auto Charge Subscription Invoices** and a job at 12:00 site time (after ERPNext has raised the day's invoices) charges each subscriber's newest usable saved card **that has recurring consent** for their outstanding subscription invoices on their due date, not before. A declined charge is retried every day for 30 days after the due date. An invoice due the day it is raised is charged at noon that day. The default is off, and invoices are collected by hand with **Charge saved card**.

Recurring consent is stored on the saved card (**Paystack Customer Authorization**: `recurring_consent`, `consent_at`, `consent_text`), copied from the Payment Log of the checkout where the customer ticked the recurring-charge box. A card saved on a one-off payment, or by the portal's card check, has none. The customer can still pay with it themselves, but the job never charges it. Consent is only ever added, so a later one-off payment with the same card keeps it. The patch `backfill_authorization_consent` fills in cards saved before the card held consent, only for customers whose card-saving logs all carry consent.

The job skips:

- an invoice no ERPNext Subscription raised,
- an invoice that already has a Paystack collection open or settled,
- an invoice whose due date has not come, or came 30 or more days ago,
- a customer with no usable card on file that has recurring consent,
- a customer in a Commercial Customer Group.

It attempts at most 50 invoices per company per run. A declined card is recorded against its
own invoice and the batch carries on.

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

## Customer emails

### Payment request email for invoices and orders

When a Sales Invoice or Sales Order is submitted, the app creates a Paystack **Payment Request** for the amount still unpaid, and ERPNext emails it to the customer. ERPNext attaches the invoice or order as a PDF in its default print format and logs the email on the document's timeline.

Switch each one on in the **Customer Emails** section of the company's enabled **Paystack Gateway Setting**:

- **Email a Payment Request When a Sales Invoice Is Submitted**
- **Email a Payment Request When a Sales Order Is Submitted**

The request is made in the background after the submit is saved, so a mail or gateway error never stops the document from submitting. A failure is written to the Error Log on that document. The email goes to the document's contact email, else the customer's email. A customer with neither gets a comment instead.

No payment link is made for a credit note or a document with nothing unpaid. A subscription invoice that the noon job will charge to a saved card gets the [card notice](#card-notice) instead, and a customer in a Commercial Customer Group gets the [plain invoice](#commercial-customers). A Sales Order goes to every customer with a link, saved card or not, except Commercial customers, who get nothing. If an open request already exists, nothing new is sent. To send again, cancel the open request and create a new one (ERPNext hides **Resend Payment Email** once a Paystack request has its link, because its status is then Initiated). If the send fails, the request is undone and the error is logged on the document, so nothing half-sent is left behind.

Another app that sends the customer its own message for one document sets `doc.flags[SKIP_EMAIL_FLAG] = True` (from `frappe_paystack.utils.customer_emails`) before it submits; that document then gets no email.

The subject is `Your invoice from <company> | <invoice>` or `Your order from <company> | <order>`.

### Card notice

A subscription invoice that a saved card with recurring consent will pay gets the same invoice email, without the Pay Now block and with no Payment Request or link. A box says that the customer's card ending in the last four digits will be charged the invoice amount on the due date at 12:00 (or at the next 12:00 when the due date has passed), and to contact the office first to use a different card or ask a question. The card's authorization code never appears. It is sent from `utils/invoice_emails.py` from `templates/emails/invoice_card_notice.html`, which extends `invoice_layout.html`, and has the PDF attached. The hour is `COLLECTION_HOUR` in `utils/subscription.py`, which `hooks.py` also uses for the schedule.

### Commercial customers

List the Customer Groups that pay by EFT in **Commercial Customer Groups** on the Paystack Gateway Setting. Customers in a listed group, or any group below it, never get a Paystack link, a Payment Request or an automatic card charge. A submitted invoice emails them the plain invoice (`templates/emails/invoice_plain.html`): the invoice details, the PDF attached and the EFT terms with the invoice number as reference. It replaces the Notification **Auto Send Invoice to Contact**, which must stay switched off or customers get two emails. A commercial Sales Order sends no payment email. The group is read from the Customer when the invoice is submitted.

The same checkbox, **Email a Payment Request When a Sales Invoice Is Submitted**, switches all three invoice emails.

### Seeing the email

The request's **Message** field shows the template with its Jinja, because ERPNext renders it only when it sends. The email as the customer gets it is the **Communication** in the invoice's or order's activity, and in **Email Queue**.

On a dev site, set `mute_emails` in the site config and add a default outgoing Email Account. Without an outgoing account the send fails and nothing appears in the activity.

### Sending one by hand

On the invoice or order, click **Create → Payment Request** and submit it. The customer gets the same email (ERPNext's subject, `Payment Request for <name>`, which you can change before submitting).

### Saving a card needs a tick

Whenever a card is kept (a subscription pay link, the portal's card check, or a new card ticked "Save my card details for future payments" on a one-off payment) the checkout shows a required box: "I authorise {company} to charge this card automatically for my subscription invoices on their due date, and for any invoice or order that becomes overdue, until I remove the card or cancel." A subscription link says its own amounts first and adds "You also agree that {company} may charge this card for any invoice or order that becomes overdue, until you remove the card or cancel." Paying with a card that is already saved shows no box. The tick stores the consent, its time and the words on the card. Every consent counts for overdue invoices and orders too, including those given before the overdue wording (owner, 2026-12-01).

### Overdue invoices and orders

With **Auto Charge Subscription Invoices** on, the 12:00 job also looks at invoices without a subscription and Sales Orders that went overdue within the look-back window (**Collection Look-back (Days)** on the Paystack Gateway Setting, default 60) (an order is overdue after its delivery date, with nothing billed). For a customer with a card they ticked the overdue wording for, the first run emails a card notice and the next day's run charges the card, oldest first. It never charges a Commercial customer, a document with a charge in progress, or the later documents of a customer whose card was declined that day.

### Payment reminders

Tick **Send Payment Reminders** on the Paystack Gateway Setting (off by default). At 12:00, after the card charges, the job raises one ERPNext **Dunning** for each unpaid invoice that is 3, 7 and 14 days past its due date, and emails it with the invoice PDF. A reminder goes at most once a day, one level at a time, for invoices within the look-back window (**Collection Look-back (Days)**, 60). The days, the **Late Fee (%)** (10) and **Pause Service After (Days Overdue)** (30) are fields in the same **Payment Reminders** section.

- **Late fee on the invoice.** An invoice nobody has paid anything on (outstanding equals the total; no advance, payment, journal, credit note or Paystack money; nothing unallocated from the customer since it) is cancelled and amended at its third reminder, with the fee as one **Late Fee** line (the standard Item of that name, made when missing) of the fee percent of the total. The amended invoice, named `<invoice>-1`, keeps the customer, posting and due dates, subscription and payment terms; its pay link and the reminder's PDF are its own. The old invoice's open Payment Request and unpaid pay links are closed, and both invoices get a comment. The submit-time payment email is skipped, so the reminder is the only email, and a customer who turned reminders off gets the amendment and no email. A second run changes nothing: an invoice with a Late Fee line is never reminded again. A failure is logged against the invoice and the others carry on.
- **Late fee on a Dunning.** Anything else (part paid, with an advance, a credit note or Paystack money) keeps the older way: the third Dunning carries the fee, the fee percent of what is outstanding, in the Dunning's standard fee field with no interest. The email shows the fee and the total. The pay link bills the Dunning's total, and ERPNext books the fee to the Company's **Default Income Account** as a deduction on the receipt. The Sales Invoice is not changed. The payment terms in the email templates say "Accounts overdue by 14+ days incur a 10% late fee. Service pauses after 14 days overdue." Change that text too if you change a setting.
- **Card first.** A customer whose consented card will be charged (the company auto-charges, the card is usable, the customer is not Commercial) is charged, not reminded. A declined charge, or a card that is gone, starts the reminders. A payment already in progress holds them back.
- **Commercial customers.** The same Dunning and fee, but the email has no Paystack link: it asks for an EFT of the total with the invoice number as the reference.
- **Customers who turned emails off.** A customer who switched off **Payment receipts and reminders** in the portal still gets the Dunning, with the late fee on the third, but no email. A customer with no email address gets no Dunning.
- **Older links.** A new reminder deletes the unpaid pay links of the earlier reminders, so only the newest link works and the fee cannot be skipped. A link holding money is never touched.
- **Commercial fee.** The fee stays open on the Dunning when the customer pays the invoice by EFT. Staff waive it by cancelling the Dunning, or book it with a Payment Entry against the Dunning (Create > Payment Entry on the Dunning).
- **Service pause.** A customer with an unpaid invoice overdue by the pause days gets the Customer tag **Service Paused** (filter the Customer list by it) and a comment. It is removed, with a comment, when no such invoice is left. The pause does not depend on the customer's email choice. The tag is managed by the job: do not use it by hand. The crew app reads `frappe_paystack.utils.service_pause.is_service_paused(customer)`. Setting the days to 0 stops pausing and leaves existing tags as they are.

Reminders are Sales Invoices only (not Sales Orders). A failed reminder is logged as "Paystack payment reminder failed" against its invoice and leaves no Dunning behind.

### Customers who turned emails off

With the Evergro portal installed, a customer can switch off **Invoices and payments** under Account > Notifications. That stops the optional messages: the payment receipt (and, later, reminders). The invoice email (payment link or plain invoice) and the card notice are always sent, because the terms rely on the customer receiving them. Without the portal every email is sent. The receipt Notification's condition ends with `and not doc.flags.is_receipt_opted_out`; a patch adds that on migrate unless staff changed the condition.

### Changing the email

The email is one template for invoices and orders: **Payment Gateway Account → Paystack → Default Payment Request Message**. On the company's enabled **Paystack Gateway Setting**, the **Edit payment email** button opens that account, and the message is an HTML code editor with highlighting (a display change on the standard field; saving keeps the Jinja exactly as written). ERPNext copies it into each new request's **Message**, so a change applies to requests made after it. On install and migrate the app puts its default there (`frappe_paystack/templates/emails/payment_request_message.html`) only when the field is empty or still holds ERPNext's "Please click on the link below to make your payment". It never overwrites a message you wrote.

The template is Jinja and sees:

| Variable | Value |
| :--- | :--- |
| `doc` | The Sales Invoice or Sales Order. Branch with `{% if doc.doctype == "Sales Order" %}`. Use `doc.name`, `doc.customer_name`, `doc.items`, `doc.grand_total`, `doc.outstanding_amount`, `doc.delivery_date`, and `doc.get_formatted("grand_total")` |
| `payment_url` | The Paystack checkout link |
| `frappe.utils.formatdate(...)` | Formats a date |

The app sets **Ignore XSS Filter** on both message fields (Payment Gateway Account and Payment Request), because Frappe's sanitising moves Jinja tags that sit between table rows and breaks the template. Write comparisons without `<` or `>` anyway, for example `{% if doc.discount_amount %}`.

This template is not an Email Template, so it does not appear in the **Email** dialog. The dialog gives an Email Template only the document's own fields (`name`, `customer_name`, ...), never `doc`, so a template written for the dialog must not use `doc.`.

### Payment receipt

A standard **Notification** called **Payment Received - Thank You** emails the customer a receipt when a Payment Entry is submitted. The app creates it on install and migrate, **switched off**, and never changes it after that. Switch it on and edit it in **Notification → Payment Received - Thank You**.

- It fires for a received payment from a customer (`payment_type` Receive, `party_type` Customer) whose mode of payment is in the list in its **Condition**: EFT, Bank Transfer and Paystack. Change the list there.
- It goes to the payment's **Contact Email**, which ERPNext fills from the payment's contact person (taken from the invoice when you use **Create → Payment**). A payment without one gets no receipt.
- The receipt is logged in the payment's activity as an Automated Message.
- Every Paystack payment gets the mode of payment from the gateway, so the receipt covers webhook, reopened-link and reconciliation bookings alike.
- The **Leave a Google review** button links to Evergro's Google review page, written in the message like the phone number and address. Change it there if the link changes; the portal's **Rate us on Google** uses the Company's **Google review link**.
- The message is HTML Jinja with `doc` (the Payment Entry): `doc.party_name`, `doc.name`, `doc.get_formatted("paid_amount")`, `doc.mode_of_payment`, `doc.references`.

## After payment

### Webhook handling

`frappe_paystack.api.paystack_webhook` accepts guest requests.

| Control | Behaviour |
|---|---|
| Signature | HMAC-SHA512 over the raw body, compared in constant time. The signature selects which company's gateway the event belongs to. An event no enabled gateway's secret verifies is rejected before any handler runs. |
| Source IP | Checked against **Allowed Webhook IPs** after the signature. |
| Per-IP rate limit | 100 requests per minute, answered with HTTP 429. |
| App-wide ceiling | 1000 requests per minute across every source. |
| Company scoping | A Payment Log, Refund Log or Settlement belonging to another company is refused. |
| Duplicate events | Deduplicated on the Paystack transaction id. |
| Audit | Every rejection files an Integration Request with url `webhook`. 10 throttled requests, or 10 rejected signatures, within a minute raises one Error Log. |
| Test-mode events | An unverified event whose payload says `domain: test` is filed as `Cancelled`, is not counted toward that alert and is not booked. |

A correctly signed event is answered **200 whatever happens next**. A settlement that fails is
recovered by the retry sweep.

### Booking the payment

On `charge.success` the Payment Log is stamped with the amount, currency, Paystack fee,
transaction id and payment date, and moves to `Processed`. Then:

- **Backed by a Payment Request** (Sales Order, Sales Invoice, Webshop cart): the app calls
  ERPNext's `PaymentRequest.set_as_paid()`, which creates and submits the Payment Entry. For a
  Shopping Cart Sales Order, the same call raises and submits the Sales Invoice and allocates
  the advance to it. The log moves to `Completed`.
- **No Payment Request** (Dunning, manual links): the app builds the Payment Entry against the
  suspense account, with the gateway's Mode of Payment, the Paystack reference as the reference
  number, and the amount allocated in the receivable's own currency.
- **POS Invoice**: the log is marked `Completed` and POS writes the ledger.

If the capture and what the Payment Request bills differ by more than 0.01, nothing is booked
and the mismatch is written to the log's **Errors** field.

![Completed payment](img/completed.png)

### Retry sweep

Captures stuck at `Processed` with no Payment Entry are re-driven **every ten minutes**. Each
log serves an exponential wait between attempts: 10 minutes after the first attempt, doubling
up to 8 times, capped at 24 hours.

A log moves to **`Needs Attention`** when either 12 scheduled attempts have booked nothing, or
7 days have passed since the capture. `Needs Attention` means the money was captured but
nothing booked it. It is counted by a number card, listed by **Paystack Unsettled Payments**,
and raises an Error Log naming the last recorded failure.

### Complete Payment

A Payment Log at `Processed` or `Needs Attention` with no Payment Entry shows a **Complete
Payment** button under **Actions**. It verifies the capture against Paystack first, and refuses
to book anything if Paystack reports a different amount, a different currency, a non-capture, or
no transaction. Otherwise it drives the settlement once and reports the Payment Entry back to the
form.

Only one completion of a log runs at a time. The button requires **System Manager** or
**Accounts Manager**.

The same Actions menu offers **Verify Transaction** and **Open in Paystack**.

### When a webhook never arrives

The log stays at `Pending` with no transaction id. The checkout sends the log's own name as the
Paystack reference, and reconciliation looks the payment up by it. Run **Paystack
Reconciliation** from the desk, or wait for the daily pass. If Paystack says the payment succeeded, the pass books it (Payment Entry, invoice paid) and notes that in the reconciliation row. A reference nobody paid is `Pending`, not an error.

## Refunds

Refund amounts are held in the currency Paystack **charged**.

**By hand.** Open the Paystack Payment Log and use **Actions > Refund**. The button appears on a
`Completed` or `Partially Refunded` log, and the dialog caps the amount at
`Amount Paid - Total Refunded`. Refunding requires **System Manager** or **Accounts Manager**.

**On a credit note.** Tick **Auto Refund on Credit Note**. Submitting a return Sales Invoice then
refunds the original Paystack payment for the credit note's total, capped at whatever earlier
refunds left.

Each refund creates a **Paystack Refund Log**, a draft-only record that cannot be submitted or
cancelled. On `refund.processed` the log:

1. books a reversal Payment Entry, a negative allocation against a credit note, otherwise an
   unallocated payment out of the suspense account,
2. updates the payment's **Total Refunded** and moves it to `Partially Refunded` or `Refunded`,
3. emails the customer a **Paystack Refund Receipt** PDF.

Partial refunds can be repeated up to the full captured amount. Anything beyond that is refused
on validation.

Cancelling a credit note does not reverse the Paystack refund. Cancel the reversal Payment Entry
by hand.

## Settlement and fees

Every capture books the gross into the suspense account. Paystack pays out net of its fees.

A `settlement.success` webhook records a **Paystack Settlement** carrying Paystack's gross, fees,
deductions and net, then raises one Journal Entry:

| Account | Debit | Credit |
|---|---|---|
| Settlement Bank Account | net | |
| Paystack Fee Account | fees | |
| Suspense Account | deductions | gross |

A zero fee gets no row, and so does a zero deduction. The fee is recognised at payout.

Once the entry is posted, a background job walks the payout's transactions at Paystack and stamps
each matching Payment Log with the payout that cleared it and the fee Paystack kept.

A payout is recorded but not booked when:

- the gateway has no Suspense Account, Settlement Bank Account or Paystack Fee Account set,
- Paystack paid out in a currency the company does not book in,
- the gross, fees, deductions and net do not add up within 0.01, or
- the Journal Entry itself fails.

The reason is written to the settlement's **Errors** field, and the payout is retried hourly for
30 days.

## Reports and monitoring

### Workspace

**Paystack Dashboard** shows a manager, without filtering anything, what came in, what is owed and whether auto-charge, reminders and links are working. Only **Accounts Manager** and **System Manager** see it; the queries behind its Custom cards and charts refuse anyone else. Its cards and charts are created on install and after every migrate; a card or chart that already exists is left as it is.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/paystack-dashboard-dark.webp">
  <img src="img/paystack-dashboard-light.webp" alt="The Paystack Dashboard workspace in Desk: Collections cards for today, this week and this month above a bar chart of the money collected by saved card, payment link and card check; Owed and auto-charge cards with charts of overdue invoices by age and subscribers on auto-charge; Reminders and links cards with charts of open Dunnings by level and payment links sent against paid by month; Payouts and reconciliation; Customer portal; then the older Needs Attention, Failures and Payments sections and the links to records and reports.">
</picture>

| Section | Cards and charts |
|---|---|
| Collections | **Paystack Collected Today**, **This Week** and **This Month**: the `amount_paid` of captured Payment Logs (Processed, Needs Attention, Completed, Partially Refunded, Refunded) by payment date, gross of Paystack's fee and of refunds. The week starts on the site's **First Day of the Week**. Chart **Paystack Collected by Method** splits the same three periods into **Saved card** (the log charged a saved card), **Card check** (the portal's card check, a log against a Customer) and **Payment link** (everything else: an emailed or copied link, a reminder, the portal's Pay button). |
| Owed and auto-charge | **Invoices Outstanding** (submitted, not returns) and **Invoices Overdue** (past the due date). Chart **Overdue by Age**: 0–30, 31–60 and 61+ days past the due date. **Paystack Consented Cards**: saved cards that are active, reusable, not expired and carry recurring consent. Chart **Customers on Auto-Charge**: customers with a Subscription that is not Cancelled or Completed, split by whether the noon job will charge them (the company auto-charges, the customer is not Commercial and has a consented card). |
| Reminders and links | **Paystack Failed Charges (7 Days)**: logs marked Failed in the last 7 days (by when the log last changed; it stores no failure time). **Late Fees Raised**: the fee on submitted Dunnings. **Late Fees Collected**: the Dunning fee deductions on submitted receipts. **Customers Service Paused**: customers tagged **Service Paused**. Chart **Open Dunnings by Level**: submitted, unresolved Dunnings at their highest level. Chart **Payment Links Sent vs Paid**: Paystack Payment Requests made in each of the last 6 months (submitted or later cancelled, leaving out those a saved card was charged on) against those now Paid. |
| Payouts and reconciliation | **Paystack Awaiting Payout**: captured money no settlement has paid out yet (fully refunded logs left out), **Paystack Payouts Not Booked**, **Paystack Reconciliation Mismatches**. |
| Customer portal | **Customers with Portal Login**: enabled customers with a Contact whose enabled Website User can log in. **Customers Logged In (30 Days)**: those whose user logged in in the last 30 days. **Open Referrals**: Customer Referrals at Pending; shown only on a site that has the **Customer Referral** doctype (the Evergro portal). |
| Needs Attention, Failures | **Paystack Awaiting Settlement**, **Paystack Failed Payments**, **Paystack Refunds Pending**, **Paystack Needs Attention**, **Paystack Failed API Calls**, **Paystack Errors Unreviewed**. |
| Payments | Charts **Paystack Payments Captured** (daily, last month) and **Paystack Payments by Status**. |

Sums are in the company currency and add up every company on the site.

### Reports

| Report | What it shows |
|---|---|
| **Paystack Activity** | One chronological feed of captures, refunds, payouts and API calls, newest first, each graded `Error`, `Warning` or `Info`. Filter by company, date range, severity or source. |
| **Paystack Transactions** | Transactions read live from the Paystack API for a chosen gateway. Filter by customer id, status, date range and amount. Paged. |
| **Customer Paystack Volume** | Total captured per customer, per company. |
| **Paystack Unsettled Payments** | Captures no payout has claimed, each with Paystack's fee and how many days it has waited. |
| **Paystack Settlements vs Ledger** | Each payout's Paystack gross, fees, deductions and net beside what its Journal Entry left in the ledger, plus the captures naming that payout. The **Discrepancy** column says why a payout does not tie out. Tick **Only Payouts That Do Not Tie Out** to filter. |

All five are readable by **System Manager**, **Accounts Manager** and **Accounts User**.

### Reconciliation page

**Paystack Reconciliation** shows reconciled, mismatch and pending counts and the most recent
reconciliation records. **Run Reconciliation** compares each payment against the Paystack
transaction behind it and writes a **Paystack Reconciliation Log** with `Reconciled`, `Mismatch`
or `Pending`. The page requires **System Manager** or **Accounts Manager**.

A mismatch is resolved on the **Paystack Reconciliation Log** itself: **Resolve Mismatch** asks
how it was settled and marks the row **Manual Override**, which every automated pass then leaves
alone.

### Paid another way

When a Sales Invoice or Sales Order is paid by bank transfer or cash, or is cancelled, or its Payment Request is cancelled, its Paystack link stops working. The check runs in the background after the save commits (`utils/stale_links.py`): it books any payment Paystack took, cancels the open Payment Request nobody is paying, and deletes the Pending Payment Logs. A log is deleted only when Paystack reports no payment, or an abandoned or failed one, on its last attempt. A log holding a capture, a Payment Entry or a payment still processing is kept. A comment on the document lists what was cancelled and deleted. A daily job runs the same check on every document that still has a Pending log.

### Subscription status

ERPNext recalculates a Subscription's status once a night. A Payment Entry, Journal Entry, credit note or cancellation that changes what a subscription invoice owes now queues a refresh (`utils/subscription_status.py`) that runs ERPNext's own rule a moment after the commit, saves the status only when it changed and comments on the Subscription why. A failure goes to the Error Log and the nightly job still corrects it.

### Scheduled jobs

| Frequency | Job |
|---|---|
| Every 10 minutes | Re-drive captures that produced no Payment Entry |
| Hourly | Re-drive payouts that produced no Journal Entry |
| Daily | Reconcile the last two days; stop links of documents paid another way |
| Daily at 12:00 | Collect subscription invoices and overdue documents, then send payment reminders and update paused service |

## Security

- **No card numbers.** Only Paystack authorization codes are stored, in an encrypted `Password`
  field. They are redacted out of every Integration Request and stored API response.
- **Per-company routing.** Each company has its own gateway, keys and suspense account. If one
  signing secret verifies for two companies, the event is dropped and an Error Log raised.
- **Roles that move money.** Refunding, charging a saved card and **Complete Payment** require
  **System Manager** or **Accounts Manager**.
- **Document permissions.** Creating a payment link, fetching a QR code and reading a customer's
  email each check the caller's read permission on the underlying document or Customer.
- **Rate limits.** The hosted checkout endpoint allows 30 calls per IP per minute, and
  `run_reconciliation` 5 per minute. Webhook limits are in [Webhook handling](#webhook-handling).
- **Audit trail.** Every outbound Paystack call files an Integration Request under the service
  name `Paystack`.

## Development

### Python tests

Always name the app:

```bash
bench --site your-site run-tests --app frappe_paystack
```

> **Never run `bench run-tests` bare, or with `--app erpnext` or `--app payments`**, against a
> site whose data you care about. Their `before_tests` hooks delete data with raw SQL, leaving
> nothing to recover from. This app's own hook deletes nothing.

Frappe leaves ERPNext's `_Test*` fixture records behind, and disables the scheduler for the run.

### JavaScript tests

Vitest, over `js-tests/`:

```bash
cd apps/frappe_paystack
npm install
npm test            # or: npx vitest run
npm run test:watch
```

### Browser tests

Cypress specs live in `cypress/integration/` and drive the real POS, Webshop and portal screens.
They need a development server (`bench start`, developer mode on).

```bash
cd apps/frappe_paystack
npx cypress run     # or: npx cypress open
```

The base URL defaults to `http://localhost:8000`. Each spec creates its own fixtures and puts back
what it changed on teardown.

### Coverage

Run and report from `sites/`:

```bash
cd sites
../env/bin/python -m coverage run --rcfile=../apps/frappe_paystack/.coveragerc \
    -m frappe.utils.bench_helper frappe --site your-site run-tests --app frappe_paystack \
  && ../env/bin/python -m coverage report --rcfile=../apps/frappe_paystack/.coveragerc
```

Branch coverage is on and the report fails under 100%.

### Continuous integration locally

`docker/docker-compose.yml` runs the GitHub Actions jobs on your machine, against your working
tree, without touching any bench on the host.

```bash
cd apps/frappe_paystack
docker compose -f docker/docker-compose.yml run --rm quality      # lint and types
docker compose -f docker/docker-compose.yml run --rm security     # semgrep and pip-audit
docker compose -f docker/docker-compose.yml run --rm server-v15   # Python 3.12, frappe version-15
docker compose -f docker/docker-compose.yml run --rm server-v16   # Python 3.14, frappe version-16
```

See [docker/README.md](docker/README.md) for what each service covers and where it differs from
GitHub.

## Troubleshooting

| Symptom | Where to look |
|---|---|
| "This payment link can no longer be paid" | The log is settled, the link has passed **Payment Link Validity (Hours)**, or the document was cancelled or settled |
| Payment captured but nothing booked | The Payment Log's **Errors** field and the Error Log it names |
| Log stuck at **Needs Attention** | Fix the cause, then use **Actions > Complete Payment** |
| "No Payment Gateway Account is set up" | Save the Paystack Gateway Setting enabled, with a suspense account |
| Webhooks rejected | Integration Requests with url `webhook` carry the reason |
| Saved card declined | The Payment Log's **Errors** field names the Error Log |
| Payout recorded but no Journal Entry | The Paystack Settlement's **Errors** field says why |
| Suspense account will not clear | **Paystack Unsettled Payments** lists the captures still in it |
| Bank statement does not match Paystack | **Paystack Settlements vs Ledger**, with **Only Payouts That Do Not Tie Out** ticked |
| One secret serving two companies | An Error Log titled *one signing secret serves several companies*. Give each company its own key pair |

## What the app adds

**Doctypes**: Paystack Gateway Setting, Paystack Payment Log, Paystack Refund Log, Paystack
Reconciliation Log, Paystack Settlement, Paystack Customer Authorization.

**Print formats**: Paystack Invoice with Payment Link (Sales Invoice), Paystack Payment Receipt
(Paystack Payment Log), Paystack Refund Receipt (Paystack Refund Log).

**Web pages**: `/paystack-checkout/<reference>`, `/my-payments`.

## Support

Issues, feature requests and contributions:
[github.com/mymi14s/frappe_paystack](https://github.com/mymi14s/frappe_paystack).

Test in Paystack Test Mode before going live.

## License

MIT
