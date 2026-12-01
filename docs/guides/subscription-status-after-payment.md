---
title: Subscription status after a payment
---
ERPNext works out a **Subscription**'s status once a night. A customer who paid at 13:00 would show as **Unpaid** until the next night, in Desk and in the portal. The app refreshes the status within a minute of the payment instead, using ERPNext's own rule, so the two never disagree.

To find it: Desk (`/app`) > **Subscription** > open the subscription. The status is in the title and in the **Status** field. The reason for a change is a comment in the activity.

## 1. When it runs

The status is recalculated after any of these is submitted or cancelled, for each subscription named on the invoices it touches:

- a **Payment Entry** (Receive),
- a **Journal Entry** that settles an invoice,
- a **Sales Invoice**, which covers a credit note and cancelling an invoice.

It runs in the background, after the save commits. A failure never blocks or rolls back the payment. It goes to the Error Log as "Subscription status refresh failed: <subscription>", and the nightly job corrects it anyway. A **Cancelled** subscription is left alone.

## 2. See it work

1. Open a subscription whose invoice is unpaid. The status is **Unpaid**.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/subscription-unpaid-dark.webp">
  <img src="../images/guides/subscription-unpaid-light.webp" alt="A Subscription in Desk with the status Unpaid in the title and in the Status field, the customer Guide Demo Lawns, and one linked Sales Invoice under Connections">
</picture>

2. Pay the open invoice another way, for example **Create** > **Payment** on the invoice with the mode **EFT**, then submit it.
3. Wait up to a minute and refresh the subscription. The status is **Active**, and the activity has a comment such as "Status changed from Unpaid to Active because of Payment Entry ACC-PAY-2026-00103."

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/subscription-status-comment-dark.webp">
  <img src="../images/guides/subscription-status-comment-light.webp" alt="The activity of the Subscription after the payment: a comment saying Status changed from Unpaid to Active because of Payment Entry, above the field change entries from earlier">
</picture>

The status is saved only when it changed, so a payment that changes nothing leaves no comment.

## 3. What the customer sees

The portal and the subscription both show the new status at once, with no wait for the nightly run.

## 4. What can go wrong

| What you see | Why | What to do |
| :--- | :--- | :--- |
| The subscription stays **Unpaid** after a full payment | Another, older invoice on the same subscription is still unpaid. ERPNext keeps the subscription unpaid while any invoice is open | Settle or write off the old balance |
| It stays **Unpaid** after a part payment | The invoice still owes money | Nothing. This is correct |
| The status has not changed after a minute | The background job has not run yet, or it failed | Check the Error Log for "Subscription status refresh failed". The nightly job fixes it |
| A subscription shows **Active** with an unpaid invoice | The invoice is not past its due date yet | Nothing. ERPNext changes it when the due date passes |

## 5. Related pages

- [Auto-charge on the due date](auto-charge-on-the-due-date.md)
- [Find lost payments with reconciliation](find-lost-payments-with-reconciliation.md)
