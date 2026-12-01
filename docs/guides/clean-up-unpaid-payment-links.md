---
title: Clean up unpaid payment links
---
A customer often pays an invoice by bank transfer or cash after we sent them a Paystack link. Without a clean up, the link would stay open, the customer could pay twice, and the Pending list would fill with links nobody will use. The app stops the link on its own and deletes the unpaid **Paystack Payment Log**. A log that holds money is never deleted.

To find it: nothing to switch on. See the result in **Paystack Payment Log** (filter **Status** = **Pending**) and in the comment on the invoice or order.

## 1. When it runs

| Trigger | What happens |
| :--- | :--- |
| A Payment Entry that pays a Sales Invoice or Sales Order in full is submitted (a bank transfer, cash, EFT) | The check runs in the background right after the save commits |
| A Payment Request is cancelled | Same check |
| A Sales Invoice or Sales Order is cancelled | Same check |
| Every night (the daily long job) | The same check on every document that still has a Pending log whose document owes nothing, or whose request is cancelled |

A part payment leaves the link open. A Payment Entry made by Paystack itself changes nothing, because its log is already **Completed**.

## 2. What it does

1. It asks Paystack about the last attempt of each log. If Paystack took a payment, the app books it. It does not delete that log.
2. It cancels the open Payment Request nobody is paying. If ERPNext has already marked the request **Paid** because the invoice is now paid, there is nothing to cancel.
3. It deletes the **Pending** logs, but only when Paystack reports no payment, or an abandoned or failed one, on the last attempt. A log with a capture, a Payment Entry, or a payment still being processed is kept.
4. It writes a comment on the invoice or order saying what it did.

## 3. Check it by hand

To see which links are still open, filter **Paystack Payment Log** by **Status** = **Pending**.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/payment-log-list-dark.webp">
  <img src="../images/guides/payment-log-list-light.webp" alt="The Paystack Payment Log list filtered to the status Pending, with columns for ID, Company and Status and 20 of 91 rows shown">
</picture>

1. Create an invoice and look at its link (**Paystack** > **Pay now**).
2. Create a Payment Entry for the full amount with the mode **EFT** or **Bank Transfer** (**Create** > **Payment**).
3. Wait a few seconds and refresh the invoice.

The invoice's activity now has the comment, for example "Paystack link stopped. Payment Requests cancelled: none. Payment Logs deleted: m3tj5f4k9a." The log is gone from the list.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/invoice-before-bank-transfer-dark.webp">
  <img src="../images/guides/invoice-before-bank-transfer-light.webp" alt="The activity of an unpaid Sales Invoice before the bank transfer, showing only the invoice email and the creation entries, with no comment about a Paystack link">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/invoice-after-bank-transfer-dark.webp">
  <img src="../images/guides/invoice-after-bank-transfer-light.webp" alt="The activity of the same invoice after it was paid by bank transfer, with a new comment: Paystack link stopped. Payment Requests cancelled: none. Payment Logs deleted, followed by the log name">
</picture>

## 4. What the customer sees

The old link now says **Payment link not found**: "This payment link is invalid or has been removed. Please contact us for a new one." They cannot pay twice.

<img src="../images/guides/checkout-link-stopped-light.webp" alt="The checkout page for a removed link: a red exclamation mark and the heading Payment link not found with the text This payment link is invalid or has been removed. Please contact us for a new one.">

## 5. What can go wrong

| What you see | Why | What to do |
| :--- | :--- | :--- |
| A **Pending** log is still there after a bank transfer | The invoice still owes money (a part payment), or Paystack could not be reached | Wait for the nightly run, or check the Error Log |
| The comment says a log was kept | Paystack reported a capture or a payment in progress on it | Open the log. It is booked by the retry sweep, or use **Complete Payment**. See [Find lost payments with reconciliation](find-lost-payments-with-reconciliation.md) |
| The customer says their link stopped working but they have not paid | The invoice was cancelled, or someone else paid it | Check the invoice's activity, then send a new link if money is owed |
| A Payment Request is **Paid** and not **Cancelled** | ERPNext marks the request paid when its invoice is paid | Nothing. This is normal |

> **Note:** Cancelling a Payment Request or a document, and the nightly pass, follow the same code as the bank transfer case. Only the bank transfer was run by hand on `evergro.local` for this guide.

## 6. Related pages

- [Take a payment and send the pay link](take-a-payment.md)
- [Find lost payments with reconciliation](find-lost-payments-with-reconciliation.md)
