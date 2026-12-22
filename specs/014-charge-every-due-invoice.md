# 014 Every due invoice is charged, and none twice

Status: Built on `fix/charge-every-due-invoice`. Owner decision of 2026-12-22. Builds on specs 005, 007 and 012.

## Problem

The noon job read at most 50 subscription invoices, 50 overdue invoices and 50 orders per company. Invoices that are never charged (commercial customer, no card) filled those places, so other accounts were never settled.

## Goal

Every due document is attempted once a run. No path of the job charges a document that has a charge in flight or money waiting to be booked, even when the process dies.

## Decisions

| # | Decision | Choice |
| :--- | :--- | :--- |
| 1 | Limit | None. Oldest first |
| 2 | Where it runs | The scheduler's job queues the run on the `long` queue with a four hour limit, deduplicated. A charge waits up to 30 s for Paystack and a verify up to 10 s, so the 300 s of the `default` queue fits about 10 slow charges |
| 3 | The claim | The card on the Pending log, committed before the charge is sent. A log that was sent before is verified first (`start_attempt`) |
| 4 | Two at once | `charge_saved_card` locks the document, then looks for an unanswered or unbooked charge |
| 5 | No answer | After an hour the run verifies it: paid is booked; not found, failed or abandoned marks the log Failed |
| 6 | Kept | Card notice the day before an overdue charge, no commercial customers, recurring consent only, one company at a time |
| 7 | Declined card | Unchanged: tried again each day until the look-back window ends |

## Data

No field, no doctype.

## Phases

### Phase 1: no limit, safe long run

Build: `utils/card_charge.py`, the claim and lock in `charge_saved_card`, the queue. Check automatically: `tests/test_card_charging.py`. Check by hand: not done; it needs a test-mode card charge.

### Phase 2: one rule for pending links

Build: one claim rule for both passes. Check automatically: an unused old link does not stop a charge; a recent one does.

## Tests

`tests/test_card_charging.py`, with a fake Paystack.

## Out of scope

A cap on retries of a declined card; deploying.

## Open questions

1. A declined card is tried daily, up to 60 times. Card schemes limit reattempts (Visa about 15 in 30 days). Should retries be spaced out or capped? Confirm the current rule with Paystack.
2. A customer can still pay twice when they pay by an old checkout link, a Dunning link or EFT at the moment the card is charged, or when such a payment is not booked yet.

## Progress

- 2026-12-22: Phase 2 built. The subscription pass treated any Pending log as a claim, and `utils/stale_links.py` removes a log only when its document is paid or cancelled or its request closed, so an unused pay link stopped the card for good. Both passes now use `is_collection_claimed`; opening the checkout touches the log.
- 2026-12-22: Phase 1 built. Tests fail on the old code, including two charges from two runs at once and a lost record when the process dies.
