# 002 Remove the payment link when a document is paid another way

Status: Built and checked by hand on `evergro.local` (2026-11-30), merged into `version-15` (`6cc3577`). Production: list what the first nightly run removes (Phase 3).

## Problem

A customer often pays an invoice by bank transfer or cash after we sent them a Paystack link. The link's Payment Request stays open and its Paystack Payment Log stays Pending, so the customer can pay a second time, the open request lowers what a new link can bill, and the Pending list fills with links nobody will use. On 2026-11-30 production had 8 Pending logs, most for invoices already paid another way, and two open requests (ACC-PRQ-2026-00022 and -00030) had to be cancelled by hand.

## Goal

When a Sales Invoice or Sales Order is paid by anything other than its Paystack link, or its Payment Request is cancelled, the link stops working without anyone touching it: the open Payment Request is cancelled and its unpaid Paystack Payment Logs are deleted. A log that holds money is never deleted.

## Decisions

| Decision | Choice | Why |
| :--- | :--- | :--- |
| What happens to the log | Deleted, as the owner asked | A log for a link nobody paid has no value, and deleting it keeps the Pending list honest |
| Which logs | Status Pending only, and only after Paystack confirms no payment on any of the log's attempt references | A Pending log whose payment is being processed, or whose webhook was missed, still holds money. Deleting it would leave money unbooked |
| How Paystack is asked | `settle_paid_requests()` first, then `is_retirable()` (both in `utils/attempts.py`) | They already ask Paystack for the last attempt of each log and book a missed payment |
| Triggers | Payment Entry `on_submit` (a Receive entry allocated to a Sales Invoice or Sales Order that leaves no outstanding), Payment Request `on_cancel`, Sales Invoice and Sales Order `on_cancel` | These are the moments a link becomes wrong |
| A Payment Entry made by Paystack itself | Ignored | Its log is Completed, and the request is Paid by ERPNext |
| When it runs | Enqueued after the commit | A Paystack call must never slow down or block submitting a payment |
| Existing stale logs | A daily job runs the same check on every Pending log whose document has nothing outstanding or whose request is cancelled | Cleans up what is already there and anything a trigger missed |
| Record | A comment on the document: which request was cancelled and which logs were deleted | So staff can see why a link stopped working |

## Data

No new field or doctype. Uses `Paystack Payment Log` (`payment_request`, `linked_doctype`, `linked_docname`, `status`, `payment_reference`) and ERPNext `Payment Request`.

## Phases

### Phase 1: paid another way

Build: `utils/stale_links.py` with `remove_unpaid_links(doctype, name)`: settle what Paystack took, then for each open request that `is_retirable()`, cancel it and delete its Pending logs; leave a comment on the document. The Payment Entry `on_submit` hook enqueues it for each fully paid Sales Invoice or Sales Order it references.

Check automatically: a bank transfer that pays an invoice in full cancels its request and deletes its Pending log; a partial payment leaves both; a log whose last attempt Paystack reports as successful is booked, not deleted; a log with a payment still processing is kept; a Paystack-made Payment Entry changes nothing.

Check by hand: on `evergro.local`, make a link for an invoice, pay the invoice by bank transfer, open the old link: it says not found, and the invoice timeline has the comment.

### Phase 2: cancelled request or document

Build: the same function from Payment Request, Sales Invoice and Sales Order `on_cancel`.

Check automatically and by hand: cancel a request, its Pending log is gone and the link says not found.

### Phase 3: daily clean up and production

Build: a daily scheduled job over Pending logs whose document has nothing outstanding or whose request is cancelled. Deploy and run it once on production; list what it removed.

## Tests

`frappe_paystack/tests/test_stale_links.py`. Paystack calls are mocked with the shapes `paystack_transaction()` returns.

## Out of scope

- Refunding a customer who pays twice.
- Expiring links by age (the gateway's `payment_link_validity_hours` already does that).

## Open questions

- None. The owner asked for deletion; this spec only adds the guard that a log holding money is never deleted.

## Progress

- 2026-11-30: Spec written. Production clean-up done by hand the same day: ACC-PRQ-2026-00022 and ACC-PRQ-2026-00030 cancelled.
- 2026-11-30 (lane A): Phases 1 to 3 built in `utils/stale_links.py`, with hooks for Payment Entry `on_submit`, Payment Request, Sales Invoice and Sales Order `on_cancel`, and `remove_all_unpaid_links` in `daily_long`. 13 tests in `tests/test_stale_links.py`; with the Paystack guard disabled the "took payment" and "still processing" tests fail. Changes from the plan: (1) the hooks only enqueue; the job decides, and does nothing while the document still owes money and no log's request is dead, so a part payment or a sibling request being cancelled changes nothing; (2) a Pending log with a Payment Entry or `amount_paid` is never a candidate, besides the Paystack check; (3) a Paystack error other than "not found" aborts the check and deletes nothing, and the daily job logs it per document; (4) the paid-in-full tests clear `outstanding_amount` directly instead of booking a Payment Entry, because the test company has no USD bank account. The hook list does not skip a Paystack-made Payment Entry: its request is Paid and its log Completed, so the job finds nothing to do.
- 2026-11-30 (pre-deploy check): checked by hand on `evergro.local`. A link was made for a Sales Invoice, the invoice was paid by a Payment Entry, and within seconds the Payment Log was deleted, the invoice got the "Paystack link stopped" comment and the old checkout URL showed "invalid or has been removed". The Payment Entries were cancelled afterwards.
