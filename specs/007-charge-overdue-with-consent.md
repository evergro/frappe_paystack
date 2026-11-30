# 007 Consent box and charging overdue documents

Status: Phases 1 and 2 done and merged into `version-15`. Waits for the owner's push and deploy.

## Problem

Spec 006 charges a saved card only with recurring consent, but the box is only on a subscription pay link. A card saved from the portal card check, or from a one-off payment's "Save my card" tick, carries no consent, so it is never charged (spec 006 open question 1). The owner also wants a customer who saves a card to agree that any overdue invoice or order is charged to it. Today collection charges subscription invoices only.

## Goal

- Saving a card always needs one required tick, with wording that says what will be charged.
- A card ticked that way is charged, at 12:00, for the customer's overdue invoices and orders, oldest first, after the customer has had a notice.

## Decisions

| Decision | Choice | Why |
| :--- | :--- | :--- |
| Wording (all variants) | "I authorise {company} to charge this card automatically for my subscription invoices on their due date, and for any invoice or order that becomes overdue, until I remove the card or cancel." For a subscription pay link the existing sentence about today's and the monthly amount comes first, then "You also agree that {company} may charge this card for any invoice or order that becomes overdue, until you remove the card or cancel." | Owner, 2026-12-01: any overdue invoice or order is auto charged to the card on file. The words stored are the words shown |
| Where the box is | The checkout page (`?embed=1` in the portal card check as well). It shows for a subscription, a card check, and a one-off payment whose "Save my card details" box is ticked with a new card. Paying with an already saved card shows none. It is required before Pay | One page, so the portal card check and the pay link cannot drift. The portal's own notice step needs no change |
| What is stored | `recurring_consent`, `consent_at`, `consent_text` on the log and, when the card is saved, on the Paystack Customer Authorization (spec 006), plus a new Check `consent_covers_overdue` on both, set when the text shown carried the overdue sentence | Earlier consents (spec 006 backfill, pay links before this change) never mentioned overdue documents. They keep charging subscription invoices and are not used for the new overdue charge. A customer gets the new wording the next time they save a card |
| Which documents | Submitted **Sales Invoices** without a subscription (the subscription path is unchanged) whose due date is before today, still outstanding, due within the last 30 days (the existing `COLLECTION_LOOKBACK_DAYS`). Submitted **Sales Orders** whose delivery date (the payment due date, spec 001) is before today, with nothing billed yet (`per_billed` 0), not closed, held or cancelled, and with an amount still payable, within the same 30 days | Overdue is what the owner said. An order already invoiced is paid through its invoice, so charging it would take the money twice. Older than 30 days is chased by staff |
| Which cards | Active, reusable, unexpired, `recurring_consent` and `consent_covers_overdue`. Never a Commercial Customer Group customer | Spec 006 rules |
| Order of charging | All documents of all companies sorted by due date, oldest first. After a declined charge the customer's later documents are skipped that day | Owner rule: oldest open invoice first. A declined card will not work for the next one |
| Notice before charging | The card notice (spec 006 template, with an order variant) is emailed the first time the 12:00 job finds the document overdue, and says it is charged tomorrow at 12:00. The charge happens on a later run, never the run that sent the notice. "Sent" is a Communication on the document with the notice subject, found by that subject | A customer is told before money moves. Using the Communication needs no new field. A customer who turned off invoice emails still gets this notice (spec 018 decision 2) |
| Safety | No charge when the document has an open collection (`has_open_collection`) or an open Payment Request being paid, and not while a notice was sent today. The same job, switch (**Auto Charge Subscription Invoices**) and 12:00 time as spec 006 | Owner rules. Never charge twice |
| Orders and the payment link | An order or invoice that will be charged still gets its pay-link email as today at submit, because the card notice is sent only when it becomes overdue | Unchanged submit emails |

## Data

New field on **Paystack Payment Log** and **Paystack Customer Authorization**: `consent_covers_overdue` (Check, read only, default 0). No other doctype or custom field.

## API contract for the portal (lane B)

The portal's card check shows `/paystack-checkout/<log>?embed=1` in an iframe, so the consent box is the checkout page's. The portal needs no call of its own. If the portal ever shows its own tick:

| Thing | Value |
| :--- | :--- |
| Method | `frappe_paystack.api.record_consent`, POST, guest allowed, rate limited |
| Arguments | `reference` (the Payment Log name, the last part of the checkout URL), `save_card` (0 or 1), `consent` (0 or 1) |
| Rule | A card is kept when `save_card` is 1, the link is a subscription, or it is a card check. Keeping a card needs `consent` 1, else a validation error "Tick the box to authorise automatic charges to this card." Called before the Paystack window opens |
| Words | `consent_text` in the checkout payload (`doc.consent_text`), built by `utils/checkout.py` `card_consent_text` (card check, one-off save) or `subscription_view` (subscription). The server stores the same words on the log and then on the card. The client never sends the text |
| Stored | Log and card: `recurring_consent`, `consent_at`, `consent_text`, `consent_covers_overdue` |

## Phases

### Phase 1: the consent box

Build: wording helper, the checkout box for the three cases, `record_consent` requires the tick whenever a card is saved and stores the flag and text, `capture_authorization` copies the flag, README. Check automatically: server tests (a card check or a one-off save without the tick is refused; with it consent, time, text and flag are stored; a saved card pay needs none; a subscription stores both sentences; the authorization gets the flag), Vitest for the page (box visible and required in each case). Check by hand: on `evergro.local` the portal Account > Card check shows the box, Pay stays off until ticked, and the saved card has consent.

### Phase 2: charge overdue documents

Build: the document lists, notice, charge in `collect_subscription_payments`, order variant of the notice. Check automatically: only consented and covering cards; never Commercial; oldest first; a declined card skips that customer's later documents; first run sends the notice and charges nothing, next run charges; open collection or Payment Request skips; a billed order is skipped; an old consent is not used. Check by hand: one overdue test invoice on `evergro.local` with a covering test card, read the notice, move the notice back a day, run the job.

## Tests

`test_overdue_collection.py`, `test_consent.py` (or the existing modules), `js-tests/checkout_page.test.js`.

## Out of scope

- Asking old customers to give the new consent again (the portal Card page can do it later).
- Documents overdue by more than 30 days, and retrying a declined card.
- Switching the setting on in production (owner).

## Open questions

1. Old consents (spec 006 backfill and earlier pay links) are not used for overdue documents. Confirm, or the owner may treat them as covering.
2. An order counts as overdue after its delivery date when nothing is billed. Confirm that is the owner's meaning.

## Progress

- 2026-12-01: Spec written.
- 2026-12-01: Phase 1 done (`d48359c`). Changes from the plan: the one-off box is the existing "Save my card details" tick plus the consent box that appears under it; `record_consent` no longer stores a consent time without consent. 5 tests in `test_consent_box.py` and 4 Vitest tests pass; the whole Vitest suite (278 before) passes. Not checked by hand in a browser.
- 2026-12-01: Phase 2 done. `utils/overdue_collection.py`, called at the end of `collect_subscription_payments`, so the overdue pass follows the subscription pass (oldest first inside the pass, not mixed with subscription invoices). Changes from the plan: "an open Payment Request already being paid" is read as the Payment Log, not the request, because every emailed pay link has an open Payment Request and a Pending log; a document is skipped when its log is Processed, Needs Attention, Completed or refunded, or Pending with a card on it (a charge sent) or touched in the last hour (a customer may be paying). `invoice_layout.html` reads an order's date, delivery date and `payable_amount`. 12 tests in `test_overdue_collection.py` pass; `test_invoice_emails` (34) pass; `test_subscription` keeps its 3 errors and 1 failure from before this spec (no gateway secret on the test site). Not run by hand against Paystack.
- Production after deploy (owner): nothing new to switch on. Overdue charging runs under the same **Auto Charge Subscription Invoices** box as spec 006, so ticking it also starts overdue charging for cards ticked with the new wording. No card has that wording until customers save one again, so nothing is charged for overdue documents on the first day.
