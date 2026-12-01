---
title: Read the Paystack Dashboard
---
The **Paystack Dashboard** is a Desk workspace that shows a manager, without any filtering, what came in, what is owed and whether auto-charge, reminders and pay links are working. Number cards and charts are made when the app is installed and after every migrate.

To find it: Desk (`/app`) > **Paystack Dashboard** in the sidebar. Only **Accounts Manager** and **System Manager** can see it. The queries behind its custom cards and charts refuse anyone else, and **Accounts User** does not see the workspace (the five reports stay open to them).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/paystack-dashboard-dark.webp">
  <img src="../images/guides/paystack-dashboard-light.webp" alt="The whole Paystack Dashboard workspace: Collections cards for today, this week and this month above a bar chart of money collected by saved card, payment link and card check; Owed and auto-charge cards with charts of overdue invoices by age and customers on auto-charge; Reminders and links cards with charts of open Dunnings by level and payment links sent against paid by month; Payouts and reconciliation; Customer portal; Needs Attention; Failures; two charts of payments captured and payments by status; and links to records, reports and the reconciliation page">
</picture>

Click a Document Type card to open the list behind it. The figures in the picture are test data from `evergro.local`.

## 1. What each section shows

| Section | Cards and charts | What it answers |
| :--- | :--- | :--- |
| Collections | **Paystack Collected Today**, **This Week**, **This Month**, and the chart **Paystack Collected by Method** | How much came in, and by which route: **Saved card** (a stored card was charged), **Card check** (the portal's card check) or **Payment link** (an emailed or copied link, a reminder, the portal's **Pay** button) |
| Owed and auto-charge | **Invoices Outstanding**, **Invoices Overdue**, **Paystack Consented Cards**, charts **Overdue by Age** and **Customers on Auto-Charge** | Who owes what, how old it is (0 to 30, 31 to 60, 61 or more days past due), and how many subscribers the noon job can charge |
| Reminders and links | **Paystack Failed Charges (7 Days)**, **Late Fees Raised**, **Late Fees Collected**, **Customers Service Paused**, charts **Open Dunnings by Level** and **Payment Links Sent vs Paid** | Whether reminders and pay links are working |
| Payouts and reconciliation | **Paystack Awaiting Payout**, **Paystack Payouts Not Booked**, **Paystack Reconciliation Mismatches** | Money Paystack has not paid out yet, and what needs a look |
| Customer portal | **Customers with Portal Login**, **Customers Logged In (30 Days)**, **Open Referrals** | Whether customers use the portal. **Open Referrals** shows only when the Evergro portal's **Customer Referral** doctype exists |
| Needs Attention, Failures | **Paystack Awaiting Settlement**, **Paystack Failed Payments**, **Paystack Refunds Pending**, **Paystack Needs Attention**, **Paystack Failed API Calls**, **Paystack Errors Unreviewed** | Money that was captured but not booked, and errors to read |
| Payments | Charts **Paystack Payments Captured** (daily, last month) and **Paystack Payments by Status** | The trend |

How the figures are counted:

- **Collected** adds the amount paid on captured Payment Logs (**Processed**, **Needs Attention**, **Completed**, **Partially Refunded**, **Refunded**) by payment date. It is gross of Paystack's fee and of refunds. The week starts on the site's **First Day of the Week**.
- **Customers on Auto-Charge** counts customers with a Subscription that is not Cancelled or Completed. They are on auto-charge when the company auto-charges, they are not Commercial and they have a usable consented card. See [Auto-charge on the due date](auto-charge-on-the-due-date.md).
- **Late Fees Collected** adds the Dunning fee deductions on submitted receipts. See [Payment reminders and Service Paused](payment-reminders-and-service-pause.md).
- **Paystack Failed Charges (7 Days)** counts logs marked **Failed** that changed in the last 7 days.
- Sums are in the company currency and add up every company on the site.

## 2. Reports and pages

The bottom of the workspace links to the records and reports: **Paystack Activity**, **Paystack Transactions**, **Customer Paystack Volume**, **Paystack Unsettled Payments** and **Paystack Settlements vs Ledger**, and to the [reconciliation page](find-lost-payments-with-reconciliation.md). All five reports can be read by **System Manager**, **Accounts Manager** and **Accounts User**.

## 3. What can go wrong

| What you see | Why | What to do |
| :--- | :--- | :--- |
| The workspace is missing from the sidebar | Your user has neither **Accounts Manager** nor **System Manager** | Ask for the role |
| A card shows **Loading...** for a few seconds | The cards load one by one | Wait. A card that never loads has an Error Log entry |
| **Paystack Failed Payments** or **Paystack Failed API Calls** is large on a dev site | Tests and test payments leave failed rows | Read **Paystack Activity** before you worry |
| A count shows as money, or money as a count | The card has the wrong currency set | Count cards are created with no currency. Tell a developer |
| **Open Referrals** is missing | The Evergro portal is not installed | Nothing. It is hidden on purpose |

## 4. Related pages

- [Auto-charge on the due date](auto-charge-on-the-due-date.md)
- [Find lost payments with reconciliation](find-lost-payments-with-reconciliation.md)
- [Payment reminders and Service Paused](payment-reminders-and-service-pause.md)
