# 005 Subscription invoices are charged on their due date

Status: Done, merged into `version-15` (`6fff3e2`). The real-charge hand check is pending (dev has no saved test card).

## Problem

The daily subscription collection (`utils/subscription.py` `collect_subscription_payments`) charges the saved card for every unpaid subscription invoice the night it is raised. It never reads `due_date`. A merchant who gives customers a later due date (ERPNext's `Subscription.days_until_due`, or an app that sets the due date, such as the Evergro portal's billing day, portal spec 016) has the card charged before the day the customer agreed to.

The 30-day lookback counts from `posting_date`. An invoice raised on the 1st and due on the 28th is only retried once or twice after a declined charge before it drops out of the queue, so a missed payment is never collected.

## Goal

A subscription invoice is charged on its due date, not before. A declined charge is retried every day for 30 days after the due date. Invoices whose due date is the day they are raised (the ERPNext default) are charged exactly as today.

## Decisions

| Decision | Choice | Why |
| :--- | :--- | :--- |
| When an invoice is charged | Only when `due_date <= today` | `due_date` is the standard field ERPNext and every app already use for "when the money is owed". This app needs no knowledge of how the due date was chosen |
| Retry window | 30 days from `due_date` (`due_date > today - 30`), replacing the `posting_date` filter | The window must start when the charge is allowed to start, or a late due date eats the retries |
| Order of the queue | `due_date asc` | The oldest debt is charged first when the 50-invoice limit is reached |
| Constants | `COLLECTION_LOOKBACK_DAYS` and `COLLECTION_LIMIT` stay as they are | Only the field they apply to changes |
| Setting | No new setting. **Auto Charge Subscription Invoices** still switches the whole job on and off | A merchant who wants to charge on the day the invoice is raised already has it: the due date is that day unless something sets it later |
| Behaviour change for existing invoices | An unpaid subscription invoice with a due date in the future stops being charged until that date | This is the fix. On `evergro.local` the GM2423HF Unpaid subscription has `days_until_due = 7`; its invoices are charged 7 days later than today |

## Data

No new field or doctype. Reads `Sales Invoice.due_date`, which ERPNext always sets on a submitted invoice.

## Phases

### Phase 0: check the facts

Confirm on `evergro.local` that every submitted subscription invoice has a `due_date` (no NULLs), and that a Subscription with `days_until_due` raises an invoice whose `due_date` is `posting_date + days_until_due`. Record both in Progress.

### Phase 1: charge on the due date

Build: in `collectable_invoices`, replace the `posting_date` filter with `due_date <= today` and `due_date > today - COLLECTION_LOOKBACK_DAYS`, ordered by `due_date asc`. Update the README **Subscriptions** section (the job charges invoices whose due date has come, and retries for 30 days after it) and add a change log entry.

Check automatically, in `tests/test_subscription.py`:

- An invoice due today is collectable.
- An invoice raised today and due tomorrow is not collectable.
- An invoice raised 40 days ago and due 5 days ago is collectable (the old posting-date window dropped it).
- An invoice due 30 days ago is dropped.
- The two posting-date tests (`test_an_invoice_dated_today_is_inside_the_lookback`, `test_an_invoice_on_the_lookback_edge_is_dropped`) are rewritten for `due_date`.
- Revert the change: the "due tomorrow" and "raised 40 days ago" tests fail.

Check by hand: on `evergro.local`, with a saved test card, submit a subscription invoice due tomorrow and run `frappe_paystack.utils.subscription.collect_subscription_payments`: no Payment Log. Set its due date to today, run again: the card is charged and the invoice is paid.

## Tests

- `tests/test_subscription.py` as listed in Phase 1.
- `ruff check` and `ruff format`.

## Out of scope

- One combined charge for several invoices due the same day (portal spec 016 lists it as a later nice to have; it needs a Payment Log that covers several invoices).
- Choosing or storing a billing day. That is the portal's job (portal spec 016); this app only reads `due_date`.
- Telling the customer that a charge was declined.

## Open questions

None.

## Progress

- 2026-11-30: Spec written, asked for by the owner together with portal spec 016. Must reach production before or with portal spec 016, or customers who choose a billing day are charged on the day the invoice is raised.
- 2026-11-30: Phase 0 done on `evergro.local`. 4 submitted subscription invoices, 0 with a NULL `due_date`. ERPNext writes the Subscription's `days_until_due` into the invoice's payment schedule (`subscription.py` line 452) and `set_due_date` copies the latest schedule date to `due_date` (`accounts_controller.py` line 3049), so `due_date = posting_date + days_until_due`. The one dev invoice of ACC-SUB-2026-00004 (days_until_due 7) shows `due_date = posting_date` only because it was raised on 17 Nov, before the Subscription was changed on 29 Nov.
- 2026-11-30: Phase 1 done. `collectable_invoices` filters `due_date` between today minus 29 days and today (the same 30-day window as before, now counted from the due date) and orders by `due_date asc`. Five tests in `TestSubscriptionInvoiceLink` replace the two posting-date tests; with the change reverted, "due tomorrow" and "raised 40 days ago" fail. README and a change log entry (`v15_6_0.md`) updated. Changed from the plan: `tests/factories.py` `create_plan` now sets `custom_visits_per_month` when the Subscription Plan has it, because the portal app's validation rejects a plan without it and made all 27 existing subscription tests error on dev (a baseline failure, now fixed). Hand check with a real charge not done: no saved test card on dev; the selection is covered by the tests.

**Handoff (lane A):** 005 is done and squash merged into local `version-15` (`6fff3e2`, branch `feat/005-charge-on-due-date` kept). Next: spec 004 Phases 0 to 5 (branch from `version-15`, `feat/004-reconciliation-books-lost-payments`; do not do Phase 6, write its production compose change in Progress). Then spec 002. Gotchas: run tests on `bench --site test-paystack.local run-tests --app frappe_paystack --module frappe_paystack.tests.test_x` (a whole-app run fails while generating test records; run module by module). Lint tools are not installed: use `uvx isort --check-only`, `uvx black --check`, `uvx flake8` on the changed files. `scripts/generate_tree.py` does not exist in this repo. Baseline on `evergro.local` (module by module, with other lanes deadlocking): OK were checkout_csrf, checkout_guest, checkout_lines, company_routing, factories, health_cards, migration, multicurrency, needs_attention, payable, reports, sweep, utils, webhook_rate_limit; failures seen (not investigated, rerun on test-paystack.local first): test_dunning and test_portal_state (Invoice Portion must match the Payment Schedule), test_pos and test_setup (`request_for_payment` is not a field of POS Invoice), test_payment_gateway (Company Evergro does not match _Test Company), test_payment_log (id not found in list), test_printing ('2,500' not found), test_www_pages (KeyError customer, 44 tests), test_correlation, test_api, test_complete_payment, test_events, test_payment_entry, test_reconciliation, test_refund, test_saved_cards, test_settlement, test_settlement_backoff, test_activity (many of these were Deadlock 1213 from other lanes, so unreliable). test_subscription was 27 of 27 erroring on the portal's `custom_visits_per_month` validation until the factory fix in 005, now 30 of 30 pass.
