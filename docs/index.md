---
title: Frappe Paystack docs
---
Frappe Paystack takes card payments for Evergro Landscapers on ERPNext through Paystack. Customers pay by link, by saved card or automatically on their due date, and get a request and a receipt by email. The guides below are for staff who take payments and check the books, and for new developers. Each guide covers one task: what it is for, where to find it in Desk, the steps, what the customer sees and what can go wrong.

The reference pages (settings, taking payment, emails, refunds and payouts, reports, security, testing) are in [`reference/`](reference/settings-and-webhook.md) and [`development/`](development/testing.md). The [README](../README.md) is the short overview. How the app is built is in the [architecture](../ARCHITECTURE.md).

## Guides

| Guide | For |
| :--- | :--- |
| [Take a payment and send the pay link](guides/take-a-payment.md) | Staff, in Desk |
| [Saved cards and recurring consent](guides/saved-cards-and-recurring-consent.md) | Staff, in Desk |
| [Auto-charge on the due date](guides/auto-charge-on-the-due-date.md) | Staff and managers |
| [Find lost payments with reconciliation](guides/find-lost-payments-with-reconciliation.md) | Staff who check the books |
| [Clean up unpaid payment links](guides/clean-up-unpaid-payment-links.md) | Staff, in Desk |
| [Subscription status after a payment](guides/subscription-status-after-payment.md) | Staff, in Desk |
| [Customer emails and the payment message](guides/customer-emails-and-the-payment-message.md) | Staff, in Desk |
| [Payment reminders and Service Paused](guides/payment-reminders-and-service-pause.md) | Staff and managers |
| [Read the Paystack Dashboard](guides/read-the-paystack-dashboard.md) | Managers |
| [Pay from the portal](guides/pay-from-the-portal.md) | Staff and developers |

## Screenshots

Every screenshot has a light and a dark version, named `<screen>-light.webp` and `<screen>-dark.webp`, in `images/guides/`. The checkout page, the portal and emails have only a light version, because they have no dark theme. All of them use test data from `evergro.local` in Paystack Test Mode.
