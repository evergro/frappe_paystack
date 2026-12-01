---
title: Find lost payments with reconciliation
---
Sometimes a customer pays but the app never hears about it, because Paystack's webhook was refused or lost. The money is at Paystack and the invoice is still open. Reconciliation asks Paystack about each recent payment and books the ones that were paid. A payment captured by Paystack is booked by the next nightly run at the latest.

To find it: Desk (`/app`) > **Paystack Reconciliation** (a page, also linked from the **Paystack Dashboard** workspace under Pages). The records are in **Paystack Reconciliation Log**. Only **System Manager** and **Accounts Manager** can open the page.

## 1. How it works

1. Every night a job reconciles the payments of the last two days. You can also select **Run Reconciliation** at any time.
2. For each Payment Log it asks Paystack for the transaction under the log's reference.
3. If Paystack says the payment succeeded and the log is still **Pending** with no Payment Entry, the app books it the same way the webhook would (Payment Entry, invoice paid) and notes in the row that the reconciliation booked it. It never books the same Paystack transaction twice.
4. It then compares the Paystack amount with the ERPNext amount and writes a **Paystack Reconciliation Log** with the status **Reconciled**, **Mismatch** or **Pending**.

A link nobody paid is **Pending**, not an error. The reason says "Paystack has no transaction under this reference; nothing was paid."

## 2. Read the page

The four boxes show the total, **Reconciled**, **Mismatch** and **Pending** counts. The table lists the latest records with the Paystack amount, the ERPNext amount and the difference.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/reconciliation-page-dark.webp">
  <img src="../images/guides/reconciliation-page-light.webp" alt="The Paystack Reconciliation page with a Run Reconciliation button, four count boxes for Total, Reconciled, Mismatch and Pending, and a table of Payment Log, Company, Status, Paystack and ERPNext amounts, Difference, Reason and Reconciled At">
</picture>

## 3. Deal with a mismatch

1. Select a **Mismatch** row to open its **Paystack Reconciliation Log**. The **Mismatch Reason** says what disagrees, for example "Paystack captured this payment but the log is still 'Processed'".
2. Open the Payment Log it names and fix the cause.
3. Back on the reconciliation log, select **Resolve Mismatch**, say how it was settled, and save. The row becomes **Manual Override**, which every later automatic pass leaves alone.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/reconciliation-log-mismatch-dark.webp">
  <img src="../images/guides/reconciliation-log-mismatch-light.webp" alt="A Paystack Reconciliation Log with status Mismatch and a Resolve Mismatch button, showing the Paystack and ERPNext amounts, the mismatch reason, who reconciled it and when">
</picture>

## 4. Book a captured payment by hand

A Payment Log that stays at **Processed** or **Needs Attention** with no Payment Entry means Paystack took the money and nothing booked it. The app retries these every ten minutes. After 12 attempts or 7 days it moves the log to **Needs Attention**, raises an Error Log naming the last failure, and counts it on the dashboard.

1. Open the Payment Log (**Paystack Payment Log**, or follow the dashboard card).
2. Select **Actions** > **Complete Payment**.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/payment-log-needs-attention-dark.webp">
  <img src="../images/guides/payment-log-needs-attention-light.webp" alt="A Paystack Payment Log with status Needs Attention and the Actions menu open, showing Complete Payment, Open in Paystack and Verify Transaction">
</picture>

**Complete Payment** first checks the payment with Paystack. It refuses to book anything if Paystack reports a different amount, a different currency, a payment that was not captured, or no transaction. Otherwise it books once and reports the Payment Entry on the form. **Verify Transaction** shows what Paystack says. **Open in Paystack** opens the transaction on Paystack's dashboard. Both **Complete Payment** and the page need the **System Manager** or **Accounts Manager** role.

## 5. What the customer sees

Nothing, until the invoice is booked. Once it is, the invoice shows as paid and a receipt can be emailed. If a customer reopens the pay link of a payment Paystack already took, the app books it then and tells them it is paid.

## 6. What can go wrong

| What you see | Why | What to do |
| :--- | :--- | :--- |
| Many **Pending** rows | Links were sent and never paid | Nothing. They are not errors. See [Clean up unpaid payment links](clean-up-unpaid-payment-links.md) |
| **Mismatch**: Paystack captured it but the log is still Pending or Processed | The webhook was lost and booking failed | Use **Complete Payment**, then **Resolve Mismatch** |
| **Complete Payment** refuses | Amount, currency or status differs at Paystack | Open the transaction in Paystack, fix the log or book by hand |
| Webhooks are refused | The sending IP is not in **Allowed Webhook IPs** | Look at the Integration Requests with url `webhook` for the reason |

> **Note:** On `evergro.local` the webhook never arrives, so a paid test link stays **Pending** until the checkout or a reconciliation asks Paystack. The booking of a lost payment is covered by the app's tests; this page was checked for what it shows, not by paying a link in the Paystack test window.

## 7. Related pages

- [Take a payment and send the pay link](take-a-payment.md)
- [Read the Paystack Dashboard](read-the-paystack-dashboard.md)
