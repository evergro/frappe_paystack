# Frappe v16 migration (frappe_paystack)

Date: 2026-12-06
Status: **Draft.** The master spec is `portal/specs/056-frappe-v16-migration.md`. Read it first: it holds the decisions, the phases, the test plan and the open questions. This file lists only what is specific to this app.

## Problem

This app pins `frappe >=15.0.0,<16.0.0` and `erpnext >=15.0.0,<16.0.0`, and it leans on behaviour v16 changes: the default sort of list and value calls, commits inside hooks, classic print formats and the Desk screens.

## Goal

The app installs and passes its suite on Frappe and ERPNext v16, with the same payments, pay links, reminders, reconciliation and emails. Until the cutover it still runs on v15.

## Decisions

| # | Decision | Choice |
| :--- | :--- | :--- |
| 1 | Pins | `<17.0.0` in Phase 1, floor raised at the cutover. A `version-16` branch is created at the cutover, because the image build clones that branch name |
| 2 | Money code | A change to the charge, webhook or reconciliation code needs a test that fails when reverted, and a hand check with a Paystack test card before the cutover |
| 3 | Print formats | The three classic formats (`Paystack Payment Receipt`, `Paystack Invoice with Payment Link`, `Paystack Refund Receipt`) are rebuilt with the print format builder in Phase 5 |

## Doctypes

None new. Touched: the three Print Formats, the `Paystack Dashboard` Workspace, the `Paystack Reconciliation` Page, five reports.

## Data

None new. Patches stay safe to run twice.

## Phases

This app follows the master phases. Its own work in each:

### Phase 1: v16 safe code on v15

- Build: pins; 2 `FrappeTestCase` and 3 `flags.in_test` uses; explicit `order_by` on the 154 list and 478 value calls that depend on order, starting with the money paths (the collection job, the reminder job, the reconciliation job, the payment log lookups); review the 91 `frappe.db.commit()` calls, above all any reached from a `doc_events` hook; the `sendmail(now=True)` call; 5 hard-coded `/app` links; one raw SQL call.
- Check automatically: the full suite on `test-paystack.local`, with the known failing modules written down first (Phase 0). A new test per changed order dependency.
- Check by hand: pay a test invoice by link on `evergro.local` and see one Payment Entry and one receipt email.

### Phases 3 to 7

- Build: webhook signature check, collection job, reminder job and the checkout page on v16; the print formats, the dashboard and the reconciliation page JS; Chromium PDFs of the invoice and receipt.
- Check automatically: the suite on `test-paystack-v16.local`; a test that renders each print format.
- Check by hand: a Paystack test charge and webhook on the v16 site, booked once.

## Tests

As the master spec. Money paths get a revert-and-fail test.

## Out of scope

New Paystack features, other gateways, and anything in the master spec's out of scope list.

## Open questions

See the master spec. Also: is `payments` (the base app) on a v16 branch we can use? Phase 0 checks.

## Progress

- 2026-12-06: Spec written.
