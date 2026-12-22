<div align="center">

<h1>Frappe Paystack</h1>

**Paystack payments for ERPNext: pay links, saved cards, subscriptions charged on the due date, reminders with a late fee, reconciliation and refunds**

</div>

Frappe Paystack registers Paystack as a **Payment Gateway** in ERPNext, through the `payments` app. Customers pay a Sales Invoice or Sales Order from an emailed link, with a saved card, or automatically on the due date. Every payment is booked once, against the right document, as a Payment Entry. It is our fork of [`mymi14s/frappe_paystack`](https://github.com/mymi14s/frappe_paystack).

<picture>
  <img src="docs/images/guides/checkout-page-light.webp" alt="The checkout page for a demo invoice: a service card with one line and the total of R 800.00, the customer's details, and a payment method card with Add a new card, a save card tick box, the authorisation text and a Pay R 800.00 button">
</picture>

## What it does

- **Pay links.** A **Paystack** menu on Sales Invoice, Sales Order and Dunning offers **Pay now**, **Email payment link**, **Partial payment** and **Charge saved card**. A link opens the checkout page at `/paystack-checkout/<log>`.

<picture>
  <source srcset="docs/images/guides/invoice-paystack-menu-dark.webp" media="(prefers-color-scheme: dark)">
  <img src="docs/images/guides/invoice-paystack-menu-light.webp" alt="An unpaid Sales Invoice in Desk with the Paystack menu open, listing Pay now, Email payment link, Partial payment and Charge saved card">
</picture>

- **Saved cards.** The customer ticks a box to keep a card, and for recurring charges also agrees to them. We store the last four digits, the expiry and a token, never the card number. The token is a Password field and is never returned by the API or logged.

<picture>
  <source srcset="docs/images/guides/saved-card-form-dark.webp" media="(prefers-color-scheme: dark)">
  <img src="docs/images/guides/saved-card-form-light.webp" alt="A Paystack Customer Authorization record for a demo Visa card ending 4081, showing the expiry, the Reusable, Default and Active ticks and the Recurring Payment Consent tick">
</picture>

- **Subscriptions charged on the due date.** At 12:00 each day the scheduler charges the saved card for ERPNext Subscription invoices that have fallen due, and retries for the look-back window. A document with a collection already in progress is never charged twice.

<picture>
  <source srcset="docs/images/guides/gateway-auto-charge-dark.webp" media="(prefers-color-scheme: dark)">
  <img src="docs/images/guides/gateway-auto-charge-light.webp" alt="The Settlement section of the Paystack Gateway Setting with the settlement bank and fee accounts, the Auto Charge Subscription Invoices tick and a Collection Look-back of 60 days">
</picture>

- **Reminders and a late fee.** One failing invoice never stops the run. Every email subject names Evergro Landscapers and the invoice or receipt number. Overdue invoices get up to three reminders. The third cancels and amends an unpaid invoice with a **Late Fee** line. Customers who stay overdue are tagged **Service Paused**.

<picture>
  <source srcset="docs/images/guides/gateway-payment-reminders-dark.webp" media="(prefers-color-scheme: dark)">
  <img src="docs/images/guides/gateway-payment-reminders-light.webp" alt="The Payment Reminders section of the Paystack Gateway Setting with the send reminders tick, the three reminder days, the late fee percentage and the days overdue before service is paused">
</picture>

- **Reconciliation.** Each day the app checks recent payments against Paystack and flags any that disagree. A payment Paystack took that is not yet in the books is retried until it is booked.

<picture>
  <source srcset="docs/images/guides/reconciliation-page-dark.webp" media="(prefers-color-scheme: dark)">
  <img src="docs/images/guides/reconciliation-page-light.webp" alt="The Paystack Reconciliation page with counts for total, reconciled, mismatch and pending payments, a Run Reconciliation button and a table of payment logs with the Paystack and ERPNext amounts and the reason">
</picture>

- **Refunds and payouts.** Refund in full or in part by hand, or automatically when a Credit Note is submitted. Paystack payouts are booked against your bank, fee and suspense accounts.
- **A dashboard.** The **Paystack Dashboard** workspace shows what was collected, what is owed, reminders, payouts and what needs attention. Five reports sit beside it.

<picture>
  <source srcset="docs/images/guides/paystack-dashboard-dark.webp" media="(prefers-color-scheme: dark)">
  <img src="docs/images/guides/paystack-dashboard-light.webp" alt="The Paystack Dashboard workspace with cards and charts for collections, owed and auto-charge, reminders and links, payouts and reconciliation, the customer portal, needs attention and failures">
</picture>

- **Customer pages.** Customers see their payments, receipts and refunds at `/my-payments`. The checkout page also runs inside the Evergro portal as an iframe (`?embed=1`).

<img src="docs/images/guides/portal-payments-light.webp" alt="The Your Payments screen of the Evergro customer portal with Pay Current Invoice, Transactions and Active Card rows and a billing date picker">

## Installation

You need a bench with Frappe v15, ERPNext v15 and the `payments` app. The app requires Python 3.11 or newer.

```bash
cd ~/frappe-bench
bench get-app payments --branch version-15
bench get-app https://github.com/evergro/frappe_paystack --branch version-15
bench --site your-site.local install-app payments erpnext frappe_paystack
bench --site your-site.local migrate
```

If ERPNext and `payments` are already on the site, install only `frappe_paystack`. Installing creates the **Paystack** Mode of Payment, registers the Payment Gateway and builds the dashboard workspace. Then:

1. Open **Paystack Gateway Setting** and add one record for your company. Paste the public and secret keys from the Paystack dashboard into it. Keys live in that record, never in a file or in the repository. Tick **Test Mode** while you use test keys.
2. Set the **Suspense Account** and **Mode of Payment**, then tick **Enabled**.
3. In the Paystack dashboard, set the webhook URL to `https://your-site.com/api/method/frappe_paystack.api.paystack_webhook`. Send `charge.success`, `charge.failed`, `refund.processed`, `refund.failed` and `settlement.success`.
4. Run the scheduler (`bench enable-scheduler`). Retries, daily reconciliation and the noon collection depend on it.

Test in Paystack Test Mode before you go live. Dev sites never receive webhooks, so [book a test payment by asking Paystack](docs/reference/after-payment-and-refunds.md#when-a-webhook-never-arrives).

## Configuration

Settings live in **Paystack Gateway Setting**, one enabled record per company. [Settings and webhook](docs/reference/settings-and-webhook.md) lists every field.

| Field | What it holds | Default |
| :--- | :--- | :--- |
| **Public Key**, **Secret Key**, **Webhook Secret** | Paystack keys. The webhook secret is optional and falls back to the secret key | Empty |
| **Company**, **Currency** | The company that collects. The currency must equal its default currency | None |
| **Suspense Account**, **Mode of Payment** | Where each capture is booked at the gross amount, and the mode put on each Payment Entry | None |
| **Checkout Mode** | `Inline` popup or `Hosted` Paystack page | `Inline` |
| **Payment Link Validity (Hours)** | How long a link accepts payment | `0`, never expires |
| **Allowed Webhook IPs** | Only these sources may call the webhook. Empty accepts any | Empty |
| **Settlement Bank Account**, **Paystack Fee Account** | Needed to book payouts | None |
| **Auto Charge Subscription Invoices**, **Collection Look-back (Days)** | Charge saved cards for subscription invoices, and for how many days after the due date | Off, `60` |
| **Send Payment Reminders**, three reminder days, **Late Fee (%)**, **Pause Service After (Days Overdue)** | The reminder ladder | Off, `3`, `7`, `14`, `10`, `14` |
| **Auto Refund on Credit Note** | Refund when a return invoice is submitted | Off |

## Built for Evergro

This app is built around how Evergro Landscapers works: one company in South African rand, Paystack only, a customer portal, and monthly subscriptions. It still supports NGN, USD, GHS, ZAR and KES, and several companies, but we test only the Evergro way. We may make the repository private, so treat it as a reference you can read and adapt, not a supported product.

## Documentation

Start with [`docs/index.md`](docs/index.md). It has a guide for each task, and these reference pages hold the detail that used to live in this file.

- [Settings and webhook](docs/reference/settings-and-webhook.md)
- [Taking payment](docs/reference/taking-payment.md)
- [Customer emails](docs/reference/customer-emails.md)
- [After payment, refunds and payouts](docs/reference/after-payment-and-refunds.md)
- [Reports and monitoring](docs/reference/reports-and-monitoring.md)
- [Security and troubleshooting](docs/reference/security-and-troubleshooting.md)
- [Testing and continuous integration](docs/development/testing.md)

## Contributing

Read [`AGENTS.md`](AGENTS.md), [`ARCHITECTURE.md`](ARCHITECTURE.md), [`DOCS.md`](DOCS.md) and the [`specs/`](specs/). Branch from `version-15`, and write a spec before a feature. Run the tests with `--app frappe_paystack` only, because other apps' test hooks delete data. Before you commit:

| Task | Command |
| :--- | :--- |
| Backend tests | `bench --site your-site.local run-tests --app frappe_paystack` |
| Frontend tests | `npm test` |
| Lint | `isort --check-only . && black --check . && flake8 .` |

## License

This app has two parts under two licences.

- The upstream code from [mymi14s/frappe_paystack](https://github.com/mymi14s/frappe_paystack) is MIT licensed, copyright (c) 2021 Anthony Emmanuel. The notice is in [`license.txt`](license.txt) and must stay with that code.
- Evergro's changes and additions are copyright (c) 2026 Evergro Landscapers, all rights reserved. They are not licensed for use or redistribution except by Evergro. See [`LICENSE-EVERGRO.md`](LICENSE-EVERGRO.md).

To tell them apart, use git history after the fork commit `546aa26`: `git log 546aa26..HEAD`. The app declares `MIT AND LicenseRef-Evergro-Proprietary`. The MIT licence allows the upstream code to be combined with proprietary changes if its notice is kept.

This is a plain summary, not legal advice. Ask a lawyer before you rely on it.
