# 012 The reminder run survives a failing invoice

Status: In progress on `fix/payment-reminders-and-late-fee`. Owner request of 2026-12-22. Builds on specs 008, 010 and 011.

## Problem

On production the daily job `collect_subscription_payments` crashed inside `send_payment_reminders` on 18, 19, 20 and 21 December. No reminder went out after 19 December and `update_service_pauses` (which runs after the reminders) never ran.

Two chained causes, reproduced on `evergro.local` with the 21 December fixes switched off:

1. The third reminder cancels the invoice and submits an amended copy. `Sales Invoice.ignore_default_payment_terms_template` is `no_copy`, so `frappe.copy_doc` drops the bypass the billing day had set, and ERPNext then refused the old due date against the customer's "Due on Receipt" terms ("Due / Reference Date cannot be after 25-11-2026").
2. The failure handler rolled back to the savepoint `payment_reminder`, which no longer existed (MySQL 1305), because every question to Paystack files an Integration Request that Frappe commits. The second error escaped the loop, so one invoice stopped every later one. `send_payment_request_email` has the same savepoint.

Version-15 `36ad751` already holds a fix for both in the reminder job (the amendment sets the bypass, commits are held while one invoice is reminded, a lost savepoint falls back to a full rollback). It is pushed and not deployed. This spec keeps that behaviour, removes the remaining weak spots and proves the whole flow.

## Goal

A failing invoice, in any step, is logged against itself and never stops the others, the pauses or the job. The job says in the Scheduled Job Log when any invoice failed. The late fee flow is shown end to end on `evergro.local`: Dunning at day 3, 7 and 14, then the amended invoice with the fee, once.

## Decisions

| # | Decision | Choice |
| :--- | :--- | :--- |
| 1 | Isolating one invoice | One helper, `utils/isolation.py`. It holds commits while the block runs (so the savepoint cannot be released by an implicit commit), rolls back to the savepoint on failure, and if the savepoint is gone anyway it rolls back the whole open transaction. The reminder job commits before it starts and after every invoice, so the whole rollback loses only the current invoice |
| 2 | Where it is used | `payment_reminders.remind_with_savepoint` and `customer_emails.send_payment_request_email`, so there is one pattern and one test |
| 3 | Reporting | `send_payment_reminders` returns the names of the invoices that failed. After the pauses ran and everything was committed, `collect_subscription_payments` raises one error naming them, so the Scheduled Job Log shows Failed. Each invoice also has its own Error Log row |
| 4 | Pauses | `update_service_pauses` runs even when the reminder loop itself raises. A failure of the pauses is logged and does not hide the reminder failures |
| 5 | The fee | Read from `late_fee_percent`, the days from the three reminder day settings, the pause from `service_pause_days`. Nothing is hard coded in code. The 48-hour notice in the email terms is read from the portal's reschedule cut-off when that setting exists (spec 013) |
| 6 | Part paid or a Payment Entry exists | Not amended (money would be lost with the old invoice). The third reminder stays a Dunning that carries the fee, as spec 010 decided |

## Data

No field, no doctype.

## Phases

### Phase 1: isolation, failure report and pauses

Build: `utils/isolation.py`, its use in the two places, the return value of `send_payment_reminders`, the pauses always running, the summary error in `collect_subscription_payments`. Check automatically: a lost savepoint inside `send_payment_request_email` no longer raises; the pauses run when the loop raises; a run with one failing invoice returns its name, finishes the others and the job raises once at the end. Check by hand: `evergro.local`, scratch customers `pay-test-*`.

### Phase 2: the proof

Build: tests for the fee from settings, the second run, a part-paid invoice and an invoice with a Payment Entry. Check by hand: day 3, 7 and 14 on `evergro.local`, amended invoice, second run, Error Log clean.

## Tests

`tests/test_isolation.py`, `tests/test_payment_reminders.py`, `tests/test_late_fee_amendment.py`, `tests/test_customer_emails.py`, `tests/test_subscription.py`.

## Out of scope

Switching reminders on in production; deploying; changing who is amended (spec 010); WhatsApp reminders.

## Open questions

1. The job now raises after a run in which an invoice failed, so Scheduled Job Log shows Failed. Safer default kept: yes, so a failure is visible without opening the Error Log.

## Progress

- 2026-12-22: Spec written. Reproduced on `evergro.local`: with the payment-terms bypass off the day-14 reminder raises "Due / Reference Date cannot be after <posting date>" and the invoice stays as it was; `version-15` HEAD amends it and the second run adds nothing.
- 2026-12-22: Phase 1 built: `utils/isolation.py`, failure report, pauses always run, email job uses the same helper. Tests added first (fail before, pass after).
- 2026-12-22: Fixed: the run read only 50 invoices, oldest first. Invoices that had every reminder still match the query, so 50 of them stopped newer overdue invoices from ever being reminded (50 of 253 returned on the test site). The reminder query now has no limit; no paging or setting, because an invoice with nothing due costs about 13 ms on the test site and each invoice is committed on its own. The job runs on the `default` queue (300 s), shared with the card charges and followed by the pauses; watch its duration on production. Card collection keeps its limit of 50.
- 2026-12-22: Superseded in part by spec 014: the job now runs on the `long` queue, so a failed run shows in the Error Log, not in the Scheduled Job Log, and card collection has no limit of 50.
