# 009 Management cards on the Paystack Dashboard

Status: Done. Phases 1 to 4 built on `feat/009-dashboard-cards` and squash merged into local `version-15`, 2026-12-01. Waits for push and deploy.

## Problem

Management cannot see at a glance how much money came in, who owes what, which customers are on auto-charge, or whether reminders and links are working. The **Paystack Dashboard** workspace has eight number cards and two charts, and every one of them counts a failure or a backlog. Answering "what did we collect this week?" or "how much is more than 60 days overdue?" means running reports or filtering lists by hand.

## Goal

One Desk workspace where a manager sees, without filtering anything:

- money collected through Paystack today, this week and this month, split by saved card, payment link and card check;
- what customers owe, and how old the overdue part is (0–30, 31–60, over 60 days);
- how many subscribers are on auto-charge and how many cards carry recurring consent;
- failed charges in the last 7 days, open reminders by level, late fees raised and collected, and customers whose service is paused;
- payment links emailed versus paid;
- money waiting for a payout, payouts not booked and reconciliation mismatches;
- a few customer portal health numbers: customers with a portal login, portal logins in the last 30 days and open referrals (when the Evergro portal is installed).

## Decisions

| Decision | Choice | Why |
| :--- | :--- | :--- |
| Where | Extend the existing **Paystack Dashboard** workspace with new sections. No new workspace | Owner: extend, don't duplicate. One place to look. The portal cards go in the same workspace, in a **Customer portal** section, rather than a new "Evergro Overview" workspace: this app must stay general (AGENTS.md), so it should not ship a workspace named after Evergro, and the portal cards read only standard Frappe doctypes (Customer, Contact, User), which any ERPNext site with a customer portal has |
| Widgets | Standard **Number Card** and **Dashboard Chart** records, created by `setup.py` on install and on every migrate (`after_migrate`), like the eight cards the app already has. A card that exists is left alone | Frappe v15 does not sync Number Cards or Dashboard Charts from module folders, so the existing setup code is the way to ship them. Running on every migrate means a site gets a new card without a new patch |
| Simple counts and sums | **Document Type** cards with static filters where Frappe's filters can express the question (including the `Timespan` operator for today, this week, this month and the last 7 days) | Standard, no code, and staff can click through to the filtered list |
| Everything else | **Custom** cards (`method`) and **Custom** charts (a **Dashboard Chart Source** in `frappe_paystack/dashboard_chart_source/`) backed by one module, `utils/dashboard.py` | Buckets by age, by level, by how a payment was made, and joins across doctypes cannot be written as list filters. One module holds the queries, so they are tested in one place |
| Who sees it | The workspace is restricted to **Accounts Manager** and **System Manager** (either role). Every custom card and chart method also checks for one of the two roles and refuses anyone else. Document Type cards keep Frappe's own read check on the doctype | Owner asked for Accounts Manager or System Manager. These are the roles that already move money in this app (refund, charge saved card, Complete Payment). **Accounts User** loses sight of the workspace; the five reports stay readable by them |
| How a payment was made | A captured Payment Log is **Saved card** when it carries `customer_authorization` (charged on a stored card: the noon job, staff's **Charge saved card**, or the customer picking a saved card at checkout). It is **Card check** when it is linked to a Customer (the portal's card check, `utils/card_check.py`). Everything else is **Payment link** (an emailed or copied link, a reminder, the portal's Pay button, a Sales Order). Changed from the plan's "Emailed link / Card at checkout" split: the Payment Request behind a captured log is often gone or re-used, so whether it was emailed is not a reliable fact; the three routes above are what the log itself stores. Assumed, confirm (Open question 1) |
| Money collected | Sum of `amount_paid` on Payment Logs in a captured status (`Processed`, `Needs Attention`, `Completed`, `Partially Refunded`, `Refunded`), by `payment_date`. Gross of Paystack's fee and of refunds | Same set the existing **Paystack Payments Captured** chart uses. Refunds have their own card already |
| Overdue age | Sales Invoices submitted, not returns, with `outstanding_amount` > 0 and `due_date` before today, bucketed by days past `due_date`: 1–30 (labelled 0–30), 31–60, 61+ | The invoice due date is what the reminders and the service pause already use (spec 008) |
| On auto-charge | A customer with a Subscription that is not Cancelled or Completed is **on auto-charge** when their company's gateway has **Auto Charge Subscription Invoices** ticked, they are not in a Commercial Customer Group, and they have a usable saved card with recurring consent. Every other such subscriber is **not on auto-charge** | The same three rules the noon job applies (spec 006). Customers without a subscription are not billed automatically anyway, so counting them would hide the real gap |
| Consented cards | Saved cards that are active, reusable, not expired and carry `recurring_consent` | `is_usable()` on the card, so an expired card is not counted |
| Failed charges | Payment Logs at `Failed` modified in the last 7 days | The log has no failure date; `modified` is the moment it was marked Failed (a failed log is not edited again) |
| Open reminders by level | Submitted Dunnings at `Unresolved`, by the highest `dunning_level` on their Overdue Payment rows | ERPNext numbers the level on the row (spec 008) |
| Late fees raised | Sum of `dunning_fee` on submitted Dunnings | A cancelled Dunning is a waived fee |
| Late fees collected | Sum of the fee deductions on submitted Payment Entries that name a Dunning (`Payment Entry Deduction.dunning`), as ERPNext's own `get_paid_dunning_amount` reads them | The deduction is where ERPNext books a collected fee (spec 008); the Dunning's status alone does not say whether the fee or only the invoice was paid |
| Service paused | Customers whose tags hold **Service Paused** (`_user_tags`) | The tag spec 008 sets |
| Links sent versus paid | A chart over the last 6 months, by the month the request was **created**: Paystack Payment Requests that were submitted (or later cancelled), leaving out requests a saved card was charged on, against those of them now `Paid`. Changed from the plan: ERPNext leaves the request's `transaction_date` empty, so creation is the date; and `mute_email` is not used, because a link staff copy or the portal opens is a sent link too. Assumed, confirm | The Payment Request is the lasting record of a link. Payment Logs are deleted by the stale-link cleanup (spec 002), so they cannot count what was sent |
| Waiting for a payout | Sum of `amount_paid` on captured Payment Logs (not `Refunded`) with no Paystack Settlement | The settlement webhook stamps the log it paid out (README, Settlement and fees) |
| Payouts and mismatches | Reuse the existing **Paystack Payouts Not Booked** and **Paystack Reconciliation Mismatches** cards, moved into a **Payouts and reconciliation** section | No duplicates |
| Portal login | A Customer has a portal login when a Contact linked to it has an enabled User of type Website User. Logins in the last 30 days counts those users whose `last_login` is within 30 days | Standard doctypes only. Contact to Customer is the link ERPNext's own portal uses (`get_parents_for_user`) |
| Open referrals | `Customer Referral` at `Pending`. The card exists on every site, but the workspace shows it only when the `Customer Referral` doctype exists; `after_migrate` adds or removes it | Owner: skip it when the portal is not installed. A workspace that names a missing Number Card drops all of its cards in Frappe v15, so the card is always created and only its place on the workspace is conditional |
| Currency | Sums are in the company currency, across every company. Count cards and count charts are created with an empty **Currency**: a new Number Card or Dashboard Chart otherwise takes the site's default currency, and Desk then shows a count as money (found in the browser check) | Evergro runs one company in ZAR. A multi-company site would add currencies together; see Out of scope |

## Data

No new doctype or field. New records, all created by code:

- Number Cards: **Paystack Collected Today**, **Paystack Collected This Week**, **Paystack Collected This Month**, **Invoices Outstanding**, **Invoices Overdue**, **Paystack Consented Cards**, **Paystack Failed Charges (7 Days)**, **Late Fees Raised**, **Late Fees Collected**, **Customers Service Paused**, **Paystack Awaiting Payout**, **Customers with Portal Login**, **Customers Logged In (30 Days)**, **Open Referrals**.
- Dashboard Chart Sources (files in the app): **Paystack Collected by Method**, **Overdue by Age**, **Customers on Auto-Charge**, **Open Dunnings by Level**, **Payment Links Sent vs Paid**.
- Dashboard Charts of the same names.

## Phases

### Phase 1: collections

Build: `utils/dashboard.py` with the role check and the collected-by-method query; the chart source **Paystack Collected by Method**; the three collected cards; the `after_migrate` hook; a **Collections** section at the top of the workspace; the workspace roles. Check automatically: a captured log paid today with a saved card, one from an emailed request, one from a Dunning and one from the portal land in the right bucket and period; a Pending or Failed log is not counted; a user without the roles is refused; the cards' filters sum a captured log paid today. Check by hand: the workspace on `evergro.local` shows the section with numbers that match the Payment Log list.

### Phase 2: owed, cards, reminders, links and payouts

Build: the overdue-by-age, auto-charge, dunning-level and links-sent queries and their chart sources; consented cards, late fees collected; the Document Type cards for outstanding, overdue, failed charges, late fees raised, service paused and awaiting payout; sections **Owed**, **Auto-charge**, **Reminders**, **Links**, **Payouts and reconciliation**. Check automatically: one test per query with a record inside and outside each bucket (an invoice 10, 45 and 90 days overdue; a not-yet-due invoice; a consented, an unconsented and an expired card; a subscriber with and without a card and a Commercial one; a level 1 and a level 3 Dunning and a resolved one; an emailed request paid and one unpaid, a muted one; a fee deduction). Check by hand: each number on `evergro.local` against the list it summarises.

### Phase 3: customer portal

Build: portal login and recent login counts, open referrals, the **Customer portal** section, the conditional referral card. Check automatically: a website user linked to a customer counts once; a disabled user, a System User and a contact without a user do not; `last_login` 10 and 40 days ago; the referral block is added when the doctype exists and removed when it does not. Check by hand: the section on `evergro.local`.

### Phase 4: docs

Build: README (Workspace section), ARCHITECTURE, change log, screenshots `img/paystack-dashboard-light.webp` (and dark) at 1280 px with alt text, `generate_tree.py`. Check by hand: open each image.

## Tests

`tests/test_dashboard.py` on `test-paystack.local`. Each test counts before and after it adds its own records, because the test site holds a copy of the dev data. Browser check with `agent-browser` on `evergro.local` as Administrator.

## Out of scope

- EFT and cash receipts in the collected figures (the cards are Paystack only; ERPNext's own Accounts workspace covers all receipts).
- Per-company filters on the custom cards and charts, and mixing currencies on a multi-company site.
- New reports. The cards link to the existing lists and reports.
- Anything in the portal repo.

## Open questions

The owner was away while this was built; each answer below is assumed, confirm.

1. "By card, saved card and link": the app does not store which screen a customer paid from. Built as **Saved card**, **Card check** and **Payment link** (everything else, including the portal's Pay button). Assumed, confirm.
2. **Money collected** stays Paystack only; EFT and cash are left to ERPNext's Accounts workspace. Assumed, confirm.
3. Failed charges use the time the log last changed. Assumed good enough, confirm.
4. Accounts Users lose the workspace and keep the five reports. Assumed, confirm.
5. "This week" follows the site's **First Day of the Week** (Sunday on `evergro.local`). Assumed, confirm whether the week should start on Monday (a System Settings change, not code).

## Progress

- 2026-12-01: Spec written.
- 2026-12-01: Phases 1 to 3 built (`utils/dashboard.py`, `dashboard_widgets.py`, five Dashboard Chart Sources, `after_migrate` in `hooks.py`, the workspace sections and roles). Differences from the plan are marked "Changed from the plan" in Decisions (payment method split, links by creation date). The card for recent logins is named **Customers Logged In (30 Days)**, not "Portal Logins (30 Days)", because it counts customers, not logins.
- 2026-12-01: Browser check on `evergro.local` as Administrator found counts shown as money ("R 0.00" consented cards, "R 19.00" on the auto-charge donut): new Number Cards and Dashboard Charts take the site's default currency. Fixed by creating count widgets with an empty currency; test `test_only_money_widgets_carry_a_currency` fails without the fix and passes with it. Existing records on `evergro.local` and `test-paystack.local` were corrected by hand (they never reached production). Chart labels shortened so they fit a half-width chart (month names, "61+ days", Yes/No). Numbers checked against SQL: outstanding R 102,058, overdue R 27,969 (all 0–30 days), collected this week R 7,159 (29 Nov to 5 Dec), consented cards 0.
- 2026-12-01: Phase 4: README Workspace section, ARCHITECTURE (Dashboard row, tree), change log 15.11.0, screenshots `img/paystack-dashboard-light.webp` and `-dark.webp` (1280 px). Dev data note: **Customers with Portal Login** shows 143 on `evergro.local` because of e2e and demo users at example.com; 2 without them.
- 2026-12-01: Tests on `test-paystack.local`: `test_dashboard` 24 pass. Every module run on its own (the whole-app run stops before the first test, creating ERPNext's `_Test Project` record on the test site). 33 modules pass (`test_base` holds no tests). `test_setup`'s workspace test was updated for the new widgets. 11 modules fail exactly as they do on `version-15` without this change: `test_dunning`, `test_health_cards`, `test_migration`, `test_payment_gateway`, `test_payment_log`, `test_portal_state`, `test_pos`, `test_printing`, `test_settlement_backoff`, `test_setup` (POS Invoice fields) and `test_subscription`. These are test-site state, not this spec.
- 2026-12-17 (spec 061, item 8): clicking a card or chart now opens the exact list it counts. **Invoices Overdue**, **Paystack Consented Cards**, **Late Fees Collected** and **Open Referrals** (with the portal) are Document Type cards with `filters_json` and `dynamic_filters_json` (due date before today, expiry year this year or later). **Open Dunnings by Level** (by Dunning Type) and **Payment Links Sent vs Paid** (by status) are Group By charts; their two Custom chart sources are deleted. Changed from the plan: late fees collected is the fee of Resolved Dunnings, not the Payment Entry deductions; expired cards count until the year ends; links are no longer split by month or leave out saved-card requests. The two portal login cards stay Custom and open the Customer list with the counted names. Three charts stay Custom because the figure is worked out. `ensure_number_cards` and `ensure_dashboard_charts` now update the management widgets on every migrate (and recreate one whose document type changed). Tests: `TestCardsOpenTheirList` checks each card against its list.

