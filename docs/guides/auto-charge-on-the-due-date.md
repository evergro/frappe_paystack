---
title: Auto-charge on the due date
---
Auto-charge collects ERPNext **Subscription** invoices from the customer's saved card on the due date, with no one at the office doing anything. ERPNext keeps the billing calendar and raises the invoice. Paystack only collects. A card is charged only when the customer gave recurring consent for it.

To find it: Desk (`/app`) > **Paystack Gateway Setting** > open the enabled gateway > the **Settlement** section (**Auto Charge Subscription Invoices** and **Collection Look-back (Days)**).

## 1. Before you start

- The customer has an ERPNext **Subscription** that raises Sales Invoices.
- The customer has a saved card with recurring consent. See [Saved cards and recurring consent](saved-cards-and-recurring-consent.md).
- The customer is not in a **Commercial Customer Group**. Those customers pay by EFT and are never charged.
- **Auto Charge Subscription Invoices** is ticked. It is off by default, and invoices are then collected by hand with **Charge saved card**.

## 2. Switch it on

1. Open **Paystack Gateway Setting** and select the enabled gateway.
2. In **Settlement**, tick **Auto Charge Subscription Invoices**.
3. Check **Collection Look-back (Days)**. It is how many days after its due date an invoice or order is still collected. The default is 60.
4. Select **Save**.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/gateway-auto-charge-dark.webp">
  <img src="../images/guides/gateway-auto-charge-light.webp" alt="The Settlement section of the Paystack Gateway Setting with the settlement bank account and fee account on the left, and on the right the ticked Auto Charge Subscription Invoices box with its help text and Collection Look-back (Days) set to 60">
</picture>

## 3. What the job does

A job runs every day at 12:00 site time. It runs after ERPNext has raised the day's invoices, so an invoice due the day it is raised is charged at noon that day.

1. It finds each subscriber's outstanding subscription invoices that are due.
2. It charges the customer's newest usable saved card that has recurring consent, on the due date and not before.
3. A declined charge is retried every day until the look-back window ends (**Collection Look-back (Days)**, 60).
4. It charges every due invoice, with no limit on the number. A declined card is recorded against its own invoice and the batch carries on.
5. A charge is written down before Paystack is asked for the money. When Paystack does not answer, or the run is stopped half way, the next run asks Paystack what happened (after an hour): a payment it took is booked, and only a charge it did not take is tried again.

The job skips an invoice when:

- no ERPNext Subscription raised it (but see overdue invoices below),
- it is paid or being charged through Paystack, or its pay link was made or used in the last hour (an older unused link does not stop the card),
- its due date has not come, or is older than the look-back window,
- the customer has no usable card with recurring consent,
- the customer is in a Commercial Customer Group.

**Overdue invoices and orders.** The same job also looks at invoices that no subscription raised, and Sales Orders, that went overdue within the look-back window. For a customer whose card was consented, the first run emails a card notice and the next day's run charges the card, oldest first. It never charges a document that has a charge in progress, or the later documents of a customer whose card was declined that day.

## 4. What the customer sees

When the subscription invoice is submitted, the customer gets the invoice email with the PDF but no **Pay now** button. A box says their card will be charged the invoice amount on the due date at 12:00, and to contact the office first to use another card or ask a question.

<img src="../images/guides/email-card-notice-light.webp" alt="The invoice email of a customer with a saved card: Evergro header, an invoice summary with the number, date, R650,00 still to pay and the due date, the lines of the invoice, a yellow box saying the Visa card ending 4242 will be charged R650,00 on Friday 1 January at 06:00, a note that the invoice PDF is attached, contact details and the terms">

After the charge settles, the customer can get the payment receipt. See [Customer emails and the payment message](customer-emails-and-the-payment-message.md). The card's authorization code never appears in any email.

## 5. Check the result

- Open the **Paystack Payment Log** list and look for the invoice. A charge shows **Completed**. A decline shows **Failed**, and the **Errors** field says why.
- On the [dashboard](read-the-paystack-dashboard.md), **Paystack Failed Charges (7 Days)** counts declines and **Customers on Auto-Charge** shows how many subscribers the job can charge.

## 6. What can go wrong

| What you see | Why | What to do |
| :--- | :--- | :--- |
| A subscriber is never charged | No card with recurring consent, a Commercial customer, or the setting is off | Check the card, the Customer Group and the setting |
| The customer was charged a day late | The job runs at 12:00, after the invoices are raised, so the due date is the day it charges | Nothing. This is how it works |
| The charge fails every day | The card is expired, declined or needs the customer present | Ask the customer for a new card. After 30 days the job stops trying |
| Two charges for one invoice | This should not happen: the app checks for an open or settled collection first | Tell a developer straight away and attach both Payment Logs |

> **Note:** On `evergro.local` there is no real saved card to charge, and Paystack's webhook cannot reach the site, so an automatic charge cannot be run end to end there. The checks above are covered by the app's tests. Confirm the first real charge on production after the deploy.

## 7. Related pages

- [Saved cards and recurring consent](saved-cards-and-recurring-consent.md)
- [Subscription status after a payment](subscription-status-after-payment.md)
- [Payment reminders and Service Paused](payment-reminders-and-service-pause.md)
