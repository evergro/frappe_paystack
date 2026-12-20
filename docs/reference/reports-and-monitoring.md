---
title: Reports and monitoring
---
## Reports and monitoring

### Workspace

**Paystack Dashboard** shows a manager, without filtering anything, what came in, what is owed and whether auto-charge, reminders and links are working. Only **Accounts Manager** and **System Manager** see it; the queries behind its Custom cards and charts refuse anyone else. Its cards and charts are created on install and after every migrate; a card or chart that already exists is left as it is.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../img/paystack-dashboard-dark.webp">
  <img src="../../img/paystack-dashboard-light.webp" alt="The Paystack Dashboard workspace in Desk: Collections cards for today, this week and this month above a bar chart of the money collected by saved card, payment link and card check; Owed and auto-charge cards with charts of overdue invoices by age and subscribers on auto-charge; Reminders and links cards with charts of open Dunnings by level and payment links sent against paid by month; Payouts and reconciliation; Customer portal; then the older Needs Attention, Failures and Payments sections and the links to records and reports.">
</picture>

| Section | Cards and charts |
|---|---|
| Collections | **Paystack Collected Today**, **This Week** and **This Month**: the `amount_paid` of captured Payment Logs (Processed, Needs Attention, Completed, Partially Refunded, Refunded) by payment date, gross of Paystack's fee and of refunds. The week starts on the site's **First Day of the Week**. Chart **Paystack Collected by Method** splits the same three periods into **Saved card** (the log charged a saved card), **Card check** (the portal's card check, a log against a Customer) and **Payment link** (everything else: an emailed or copied link, a reminder, the portal's Pay button). |
| Owed and auto-charge | **Invoices Outstanding** (submitted, not returns) and **Invoices Overdue** (sum of what submitted, non-return invoices past the due date still owe; the card opens the Sales Invoice list with the same filters). Chart **Overdue by Age**: 0–30, 31–60 and 61+ days past the due date. **Paystack Consented Cards**: saved cards that are active, reusable and carry recurring consent, with an expiry year of this year or later (a card that expired earlier this year still counts until the year ends, because expiry has no date field). Chart **Customers on Auto-Charge**: customers with a Subscription that is not Cancelled or Completed, split by whether the noon job will charge them (the company auto-charges, the customer is not Commercial and has a consented card). |
| Reminders and links | **Paystack Failed Charges (7 Days)**: logs marked Failed in the last 7 days (by when the log last changed; it stores no failure time). **Late Fees Raised**: the fee on submitted Dunnings. **Late Fees Collected**: the fee on submitted Dunnings that are Resolved (ERPNext sets that when the invoice is paid). **Customers Service Paused**: customers tagged **Service Paused**. Chart **Open Dunnings by Level**: submitted, unresolved Dunnings grouped by Dunning Type. Chart **Payment Links Sent vs Paid**: submitted (or later cancelled) Paystack Payment Requests grouped by status. |
| Payouts and reconciliation | **Paystack Awaiting Payout**: captured money no settlement has paid out yet (fully refunded logs left out), **Paystack Payouts Not Booked**, **Paystack Reconciliation Mismatches**. |
| Customer portal | **Customers with Portal Login**: enabled customers with a Contact whose enabled Website User can log in. **Customers Logged In (30 Days)**: those whose user logged in in the last 30 days. A login lives in Contact and User, so no Customer filter can count it: these two cards open the Customer list narrowed to the names counted. **Open Referrals**: Customer Referrals at Pending; shown only on a site that has the **Customer Referral** doctype (the Evergro portal). |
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

## Clicking a card or chart

Every card opens the list of the records it counts. The cards are made again from their definition on every migrate, so a change to a card in Desk is undone; change `dashboard_widgets.py` instead.

| Card or chart | Kind | Opens |
|---|---|---|
| Invoices Overdue, Late Fees Collected, Paystack Consented Cards, Open Referrals | Document Type, with filters | The list of that doctype with the same filters. Open Referrals needs the Evergro portal; without it the card is a Custom card that shows 0 |
| Customers with Portal Login, Customers Logged In (30 Days) | Custom, the number needs Contact and User | The Customer list with the counted names |
| Open Dunnings by Level, Payment Links Sent vs Paid | Group By chart, with filters | Counts the Dunning or Payment Request list under the same filters |
| Paystack Collected by Method, Overdue by Age, Customers on Auto-Charge | Custom chart: the figure is worked out (payment method, days overdue, the noon job's rules) | Backing lists: Paystack Payment Log, Sales Invoice, Subscription |

