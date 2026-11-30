# 003 Subscription status follows its invoices the moment they are paid

Status: Built and checked by hand on `evergro.local` (2026-11-30), merged into `version-15` (`bd00b92`). Production check after the deploy.

## Problem

ERPNext recalculates a Subscription's status only once a day, in the scheduled job `create_subscription_process` (00:01 on production). Nothing recalculates it when an invoice is paid. A customer who pays at 13:00 shows as `Unpaid` until 00:01 the next day, in Desk and in the portal. On 2026-11-30 production had 8 subscriptions (ACC-SUB-2026-00011, -13, -15, -17, -19, -20, -24 and -30) marked `Unpaid` although every invoice on them was paid by bank transfer at about 13:25 that day. They were set to `Active` by hand the same day.

## Goal

When a payment, a journal entry or a credit note changes how much a subscription invoice owes, or when such a document is cancelled, the Subscription's status is recalculated within a minute, by the same rule ERPNext's daily job uses. Nobody has to wait for the next night or fix it by hand.

## Decisions

| Decision | Choice | Why |
| :--- | :--- | :--- |
| Which rule sets the status | ERPNext's own `Subscription.set_subscription_status()` | One owner for the rule. The daily job and this hook can never disagree |
| Triggers | `on_submit` and `on_cancel` of Payment Entry (Receive), Journal Entry, and Sales Invoice (covers credit notes and cancelling an invoice) | These are the documents that change a Sales Invoice's outstanding amount. ERPNext updates the invoice's status with `db_set`, so no Sales Invoice hook fires when it is paid |
| Which subscriptions | Those named in the `subscription` field of every Sales Invoice the document references (for a credit note, its `return_against` invoice) | Only those subscriptions can change status |
| How the status is saved | `db_set("status", ...)` only when it changed, with a comment on the Subscription giving the old and new status and the document that caused the change | `save()` would run the whole Subscription validation on a payment. The comment shows staff why the status changed |
| When it runs | `frappe.enqueue(..., queue="short", enqueue_after_commit=True)` | A status refresh must never block or roll back a payment. A failure goes to the Error Log titled `Subscription status refresh failed: <subscription>`, and the daily job still corrects it that night |
| Cancelled subscriptions | Left alone | `set_subscription_status()` already returns early for them |
| Where it lives | `frappe_paystack`, `utils/subscription_status.py`, next to the subscription collector | This app already owns subscription billing on our site. See open question 1 |
| Older unpaid invoices | Unchanged behaviour: any submitted, not fully paid invoice keeps the subscription `Unpaid` or `Past Due Date` | That is ERPNext's rule and it is correct for us |

## Data

No new field or doctype. Reads `Sales Invoice.subscription`, `Sales Invoice.return_against`, `Payment Entry Reference`, `Journal Entry Account.reference_type` and `reference_name`. Writes `Subscription.status`.

## Phases

### Phase 1: a payment entry refreshes the status

Build: `utils/subscription_status.py` with `refresh_subscription_status(subscription, cause_doctype, cause_name)` and `subscriptions_for_invoices(invoices)`. Payment Entry `on_submit` and `on_cancel` hooks enqueue a refresh for each subscription found.

Check automatically: in `tests/test_subscription_status.py`, an `Unpaid` subscription whose only open invoice is paid in full by a Payment Entry becomes `Active`. A partial payment leaves it `Unpaid`. Cancelling that Payment Entry makes it `Unpaid` again. A payment on an invoice without a subscription changes nothing. A Cancelled subscription stays Cancelled. The hook enqueues, and does not run the refresh while the payment is still being submitted.

Check by hand: on `evergro.local`, with the scheduler disabled, pay the open invoice of an `Unpaid` subscription by bank transfer. Within a minute the Subscription shows `Active` and its timeline has the comment.

### Phase 2: journal entries and credit notes

Build: the same refresh from Journal Entry and Sales Invoice `on_submit` and `on_cancel`.

Check automatically: a Journal Entry that settles the invoice makes the subscription `Active`. So does a credit note against the invoice for the full amount. Cancelling either one reverses the change.

Check by hand: the same as phase 1, using a credit note.

### Phase 3: production

Build: deploy. No data patch is needed, because the daily job and the hand fix on 2026-11-30 already corrected the existing statuses.

Check by hand: on production, record one real bank transfer against an unpaid subscription invoice and see the status change within a minute.

## Tests

`frappe_paystack/tests/test_subscription_status.py`, built with the existing factories in `tests/factories.py`. Tests run the enqueued function directly and assert that the hook enqueued it.

## Out of scope

- Changing ERPNext's rule that any older unpaid invoice keeps a subscription unpaid. On 2026-11-30, ACC-SUB-2026-00008, -12 and -26 were held `Unpaid` by small old balances (R180, R60 and R100). Settling or writing those off is an office task.
- Showing the subscription status in the portal differently.
- Generating invoices. That stays with ERPNext's daily job.

## Open questions

1. Is `frappe_paystack` the right home? The fix does not depend on Paystack: a bank transfer triggers it too. The alternatives are the portal (customers are the ones who see a stale status) or `evergro_core` once it exists. Recommendation: `frappe_paystack`, because it already owns subscription billing and works without the portal.

Answered 2026-11-30 (owner, question 1.6): it lives in `frappe_paystack`. Built there.

## Progress

- 2026-11-30: Spec written. Root cause found on production: the status is only recalculated by the 00:01 daily job, and the payments were entered at about 13:25. The 8 affected subscriptions were set to `Active` by hand with ERPNext's own `set_subscription_status()`. Each was checked first to compute `Active`.
- 2026-11-30 (lane A): All three phases built in `utils/subscription_status.py`, hooks on Payment Entry (submit, cancel), Journal Entry (submit, cancel) and Sales Invoice (submit, cancel; a credit note also refreshes its `return_against` invoice's subscription). 10 tests in `tests/test_subscription_status.py`. Changes from the plan: (1) ERPNext's `set_subscription_status` never sets `Unpaid`; with an unpaid invoice it leaves the status as it is, so cancelling a payment does not turn an Active subscription back to Unpaid by this hook (the daily job sets that). The tests cover paid to Active, still owing unchanged, Cancelled untouched. (2) The paid-invoice tests set the invoice status to Paid directly, as ERPNext does with `db_set`, instead of booking a real Payment Entry, because the test company has no USD bank account. (3) The Sales Invoice hook also runs on submit of every invoice; it changes nothing unless the status rule gives a different answer.
- Not yet checked by hand on `evergro.local` (pay an Unpaid subscription's invoice by bank transfer and read the status within a minute). Needs a worker for the short queue.
- 2026-11-30 (pre-deploy check): checked by hand on `evergro.local`. A demo subscription with an overdue invoice (Unpaid) went Active 3 seconds after a Payment Entry paid the invoice. Test data cancelled. Test note: `test_customer_emails` needs wkhtmltopdf to resolve the site host; on `test-paystack.local` set `host_name` to `http://evergro.local:8000` (no `/etc/hosts` line for the test site).
