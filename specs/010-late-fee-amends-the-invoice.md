# 010 The late fee amends the invoice

Status: Built on `fix/late-fee-amends-the-invoice`. Owner request of 2026-12-06. Portal side: portal spec 053.

## Problem

Spec 008 puts the 10% late fee on the third Dunning only, so the invoice never shows it and the customer's portal still shows the old amount (for example ACC-SINV-2026-00262 shows R550 with no fee). The owner wants the fee on the invoice as a real line.

## Goal

An invoice that is completely unpaid and gets its third reminder is cancelled and amended with the late fee as a line. The amended invoice has the same customer, dates, subscription links and payment terms. The customer gets the third reminder, now about the amended invoice, and nothing else.

## Decisions

| # | Decision | Choice |
| :--- | :--- | :--- |
| 1 | How | ERPNext's own amend: cancel the invoice, copy it with `amended_from` set, insert and submit. The name is `<original>-1`, `-2`, and so on. No new doctype, no field |
| 2 | The line | One row of the standard Item **Late Fee** (non-stock service item, made by the job when missing), quantity 1, rate the fee. The fee is the **Late Fee (%)** setting of the invoice total, rounded to the currency precision. A percentage discount is turned into the same amount so the fee itself is never discounted |
| 3 | Which invoices | Completely unpaid only, checked conservatively as portal `prepay_expiry` does: outstanding equals the total, no advance, no Payment Entry, Journal Entry or credit note on it, no Payment Request that is not still `Requested`, no payment log that holds money, nothing unallocated received from the customer since the invoice, and Paystack says no payment for an unpaid log. Anything else keeps spec 008's third Dunning with the fee on it |
| 4 | Idempotent | An invoice with a **Late Fee** row never gets another fee or a first reminder again. A cancelled invoice is not picked up |
| 5 | The reminders on the old invoice | Its earlier Dunnings stay as history (the cancel ignores their links). Their unpaid pay links, the invoice's open Payment Request and its unpaid pay links are closed first, so no old link can take the old amount |
| 6 | Emails | The submit-time payment link email is skipped (`SKIP_EMAIL_FLAG`). The third reminder is the only email: its pay link is the amended invoice's own, its PDF is the amended invoice, and it says which invoice it replaces. The notification-off customer still gets the amendment and no email, as in spec 008 |
| 7 | Dates and links | `posting_date`, `due_date`, `subscription`, the period dates and the payment terms are kept. `set_posting_time` is on so the posting date is not reset. Automatic advance allocation is off on the copy |
| 8 | Failure | Each invoice runs in a savepoint. A failure is rolled back whole, logged against the invoice, and the other invoices carry on |
| 9 | Comments | Both invoices get a comment naming the other and the fee |
| 10 | Portal hooks | The portal's own submit hooks (billing day, first-invoice discount, birthday discount, issued and referral notifications) skip an invoice with `amended_from`, so an amendment is not discounted twice and does not tell the customer again (portal spec 053) |

## Data

No field and no doctype. One standard Item **Late Fee**, made on demand by `utils/late_fee_amendment.py` with the Company's default income account.

## Phases

### Phase 1: the amendment

Build: `utils/late_fee_amendment.py` and its use from `payment_reminders.remind_invoice` at the fee level. Check automatically: an unpaid invoice is amended with the fee line and the right total; dates, subscription and customer kept; the old one is cancelled; a second run adds nothing; a part-paid, advance-paid, credit-noted invoice and one with money in a log fall back to the Dunning; one failing invoice does not stop the next; the old pay links are closed and the new pay link bills the new total; no submit email. Check by hand: `ACC-SINV-2026-00262` style invoice on `evergro.local`.

### Phase 2: the email, docs and tests

Build: the third reminder email about the amended invoice, README, change log. Check automatically: the email's link, attachment, subject, fee line and total.

## Tests

`tests/test_late_fee_amendment.py`, and the third-level tests of `test_payment_reminders.py` (the Dunning fee path now needs a part-paid invoice).

## Out of scope

- Amending an invoice that has any money on it.
- Changing the first and second reminders.
- Switching reminders on in production.

## Open questions

None. Assumed: an invoice for a customer with no email address is still skipped, as in spec 008.

## Progress

- 2026-12-06: Spec written.
- 2026-12-06: Phases 1 and 2 built. `utils/late_fee_amendment.py`, used from `remind_invoice` at the fee level. Changes from the plan: a draft amendment is never counted; the fee row is the standard Item **Late Fee**, made on demand; the old Dunnings are kept (cancel with `ignore_links`). 19 tests in `test_late_fee_amendment.py`; `test_payment_reminders` (35) now runs its fee tests with `is_amendable` off, as the part-paid path. Production: the third reminder amends after deploy together with portal 053 (the portal hooks must skip amended invoices first).
- 2026-12-21: production's reminder job had been stopping since 18 December. The amended invoice was refused by the customer's "Due on Receipt" terms (the replacement now ignores the payment-terms check, as the billing day does), and the rollback then found no savepoint, because every question to Paystack files an Integration Request that Frappe commits. Commits are now held while one invoice is reminded, so it is saved whole or not at all, and a lost savepoint no longer stops the run. A failed invoice therefore keeps no Integration Request for its Paystack checks.
