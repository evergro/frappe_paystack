---
title: Payment reminders and Service Paused
---
When an invoice is overdue, the app reminds the customer three times, adds a late fee on the third reminder, and tags the customer **Service Paused** after 14 days. Each reminder is an ERPNext **Dunning** that is emailed with the invoice PDF. It is off by default, and the days, the fee and the pause days are settings, not code.

To find it: Desk (`/app`) > **Paystack Gateway Setting** > the **Payment Reminders** section. The reminders are in **Dunning** (Accounting). The tag is on the **Customer**.

## 1. Switch it on

1. Open **Paystack Gateway Setting** and select the enabled gateway.
2. In **Payment Reminders**, tick **Send Payment Reminders**.
3. Check the numbers, then select **Save**.

| Field | Default | Meaning |
| :--- | :--- | :--- |
| **First Reminder (Days After Due Date)** | 3 | Days past the invoice's due date |
| **Second Reminder (Days After Due Date)** | 7 | |
| **Third Reminder (Days After Due Date)** | 14 | This reminder carries the late fee |
| **Late Fee (%)** | 10 | Of what is outstanding on the invoice |
| **Pause Service After (Days Overdue)** | 14 | A customer with an invoice this overdue is tagged **Service Paused**. 0 never pauses |

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/gateway-payment-reminders-dark.webp">
  <img src="../images/guides/gateway-payment-reminders-light.webp" alt="The Payment Reminders section of the Paystack Gateway Setting with Send Payment Reminders unticked, first, second and third reminder days of 3, 7 and 14, a late fee of 10 percent and Pause Service After set to 30 days overdue">
</picture>

> **Before you tick it on production:** settle old balances first, check the Company's **Default Income Account**, and update the terms sentence in the email templates to match your settings ("Accounts overdue by 14+ days incur a 10% late fee. Service pauses after 14 days overdue."). The sentence is plain text and does not follow the settings.

## 2. What the job does

A job runs every day at 12:00, after the card charges. For each unpaid Sales Invoice that is 3, 7 or 14 days past its due date, within the look-back window (**Collection Look-back (Days)**, 60), it raises one Dunning and emails it. It sends at most one reminder a day for an invoice, one level at a time.

- **Late fee on the invoice.** An invoice nobody has paid anything on is cancelled and amended at its third reminder: the amended invoice (`<invoice>-1`) has the fee as a **Late Fee** line, the same customer, dates, subscription and payment terms, and its own pay link. Open the old invoice to see its comment naming the new one. No Dunning is raised for it, and the reminder is the only email. The older way below is kept for an invoice with any payment, advance, credit note or Paystack money on it.
- **Late fee on a Dunning.** The third Dunning carries the fee: the fee percent of what is outstanding, in the Dunning's standard fee field, with no interest. In the example below 10% of R800.00 is R80.00 and the customer is asked for R880.00. The pay link bills the whole Dunning, and ERPNext books the fee to the Company's **Default Income Account** as a deduction on the receipt. The Sales Invoice is not changed.
- **Card first.** A customer whose consented card will be charged is charged, not reminded. A declined charge, or a missing card, starts the reminders.
- **Payment in progress.** If the customer opened or paid a pay link in the last 60 minutes, or a payment is booked or being booked, the reminder waits.
- **Commercial customers.** The same Dunning and fee, but the email has no Paystack link. It asks for an EFT of the total with the invoice number as the reference.
- **Older links.** A new reminder deletes the unpaid pay links of the earlier reminders, so only the newest link works and the fee cannot be skipped. A link holding money is never touched.
- **Emails switched off.** A customer who turned off **Payment receipts and reminders** in the portal still gets the Dunning, with the late fee, but no email. A customer with no email address gets no Dunning.

Reminders are for Sales Invoices only, not Sales Orders. A failed reminder is logged as "Paystack payment reminder failed" against its invoice and leaves no Dunning behind.

## 3. See the reminders

Open **Dunning**. Each reminder is a row. A Dunning shows the customer, and for each invoice its **Dunning Level**, the overdue days and the outstanding amount. The late fee of a level 3 Dunning is in the Dunning's fee field further down the form.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/dunning-form-dark.webp">
  <img src="../images/guides/dunning-form-light.webp" alt="A submitted Dunning for the customer Guide Demo Overdue with status Unresolved, the overdue payments table showing the invoice at dunning level 3 and 15 overdue days, and the Paystack button in the toolbar">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/dunning-list-dark.webp">
  <img src="../images/guides/dunning-list-light.webp" alt="The Dunning list with three Unresolved Dunnings for the customer Guide Demo Overdue, one for each reminder level of the same invoice">
</picture>

## 4. What the customer sees

An email with the subject `Reminder: invoice <number> is overdue | <company>`, `Second reminder: ...` or, on the third, `Final reminder: invoice <number> is overdue and a late fee applies | <company>`. The third one shows the invoice, the late fee, the total to pay and a **Pay now** button for the total.

<img src="../images/guides/email-reminder-light.webp" alt="The final reminder email: a message that the invoice is now 15 days overdue so a late fee of 10% has been added and service pauses at 14 days, the invoice summary with an amount due of R880.00, the Services Rendered table, a red box showing Late fee 10% R80.00 and Total to pay R880.00, and a Secure Payment box with a PAY NOW button">

## 5. Service Paused

A customer with an unpaid invoice overdue by the pause days gets the Customer tag **Service Paused** and a comment: "Service paused: an invoice is overdue by the pause days. It resumes when the invoices are paid." When no such invoice is left, the tag is removed and a comment says "Service resumed". The pause does not depend on the customer's email choice.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/customer-service-paused-dark.webp">
  <img src="../images/guides/customer-service-paused-light.webp" alt="A Customer in Desk with a Service Paused tag in the sidebar under Tags, and one comment on the form">
</picture>

To list the paused customers, filter the Customer list by the tag **Service Paused**, or read the **Customers Service Paused** card on the [dashboard](read-the-paystack-dashboard.md). The tag is managed by the job, so do not add or remove it by hand. The crew app reads `frappe_paystack.utils.service_pause.is_service_paused(customer)`. Setting the pause days to 0 stops new pauses and leaves existing tags as they are.

## 6. Waive or collect a late fee

- To waive it, cancel the Dunning.
- If a Commercial customer pays the invoice by EFT, the fee stays open on the Dunning. Book it with **Create** > **Payment Entry** on the Dunning, or cancel the Dunning to waive it.

## 7. What can go wrong

| What you see | Why | What to do |
| :--- | :--- | :--- |
| No reminder for an overdue invoice | The setting is off, the customer has no email, a payment is in progress, or a consented card is about to be charged | Check each in turn |
| A reminder but no email | The customer turned off **Payment receipts and reminders** in the portal | Nothing. The Dunning still stands |
| The fee is not on the first or second reminder | Only the third carries the fee | Nothing. This is how it works |
| A customer is paused by mistake | An old small balance is still overdue | Settle or write it off. The tag then goes by itself |
| "Paystack payment reminder failed" in the Error Log | A send or Dunning error on one invoice | Read the error. The next day's run tries again |

> **Note:** Send Payment Reminders is off on `evergro.local`, so for this guide the three Dunnings were created with the app's own functions (`create_dunning` and `send_reminder`) for one overdue test invoice, and the tag with `set_pause`. The daily run itself was not run on the dev site.

## 8. Related pages

- [Customer emails and the payment message](customer-emails-and-the-payment-message.md)
- [Auto-charge on the due date](auto-charge-on-the-due-date.md)
- [Read the Paystack Dashboard](read-the-paystack-dashboard.md)
