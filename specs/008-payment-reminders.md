# 008 Payment reminders, a late fee and a service pause

Status: Draft, building on `feat/008-payment-reminders`.

## Problem

Nothing chases an unpaid invoice. There is no Dunning Type and no overdue notification, and the Notification "Payment Reminder - Overdue" is never sent. The invoice terms already say "Accounts overdue by 14+ days may incur a 10% late fee", but no late fee is ever charged. Nothing records that service should stop for a customer who does not pay.

## Goal

- An invoice that stays unpaid gets three reminders, 3, 7 and 14 days after its due date. Each is an ERPNext **Dunning**, emailed with the invoice PDF.
- The third reminder adds a late fee of 10% of what is outstanding. The fee is on the reminder and is collected with it.
- A customer whose consented card is auto-charged is charged, not reminded. If the charge fails, the reminders start.
- A customer 30 days overdue is marked **Service Paused** where staff (and later the crew app) can see it. The mark is removed when the invoices are paid.

## Decisions

| Decision | Choice | Why |
| :--- | :--- | :--- |
| Record of a reminder | One submitted **Dunning** per invoice and level, with one **Overdue Payment** row. ERPNext numbers the level itself (`dunning_level` on the row: earlier submitted Dunnings on the invoice plus one) | Standard doctype, owner decision 2026-12-01. Its pay link already works (spec 001), so the link collects the fee |
| Dunning Type | None. The level is the row's `dunning_level`, the days and the fee are settings | A Dunning Type carries a flat fee and no days, so it could not hold the 10% or the rhythm. One owner for each number: the gateway setting |
| Days, fee, switch | On **Paystack Gateway Setting**: **Send Payment Reminders** (off by default), **First, Second, Third Reminder (Days After Due Date)** (3, 7, 14), **Late Fee (%)** (10), **Pause Service After (Days Overdue)** (30, 0 means never) | Owner: not constants. Off by default so the owner decides when it starts |
| Late fee | On the third Dunning, `dunning_fee` is set to the fee percent of the invoice's outstanding amount, rounded to the currency precision. Interest rate 0. Income account is the Company's **Default Income Account** (error naming it when empty) | Dunning's fee is a fixed amount, not a percentage, so the code computes it once. ERPNext books the fee as a deduction on the receipt, so the Payment Entry is the only path (no second path to money) |
| Fee on the invoice | The Sales Invoice is not changed. The fee lives on the Dunning only | A fee added to the invoice would change a submitted document and the subscription's numbers |
| Which invoices | Submitted Sales Invoices, not returns, with an outstanding amount, of a company whose enabled gateway has the switch on, due at most the look-back window ago (**Collection Look-back (Days)**, 60) | Same rule as spec 007: older invoices are chased by staff. A first run must not send three reminders and a fee to a year-old debt |
| Pace | One reminder per invoice per run, never two on one day, and a level only after its day has passed | Each reminder is a separate warning. A missed run is caught up the next day, one level at a time |
| Auto-charge first | No reminder while the card will be charged (company auto-charges, the customer has a consented card, not Commercial) or a collection is in flight or paid. A charge that failed, or a card that is gone, starts the reminders | Owner decision. A failed charge is a Payment Log with a card on it that is Failed, or Pending for more than an hour |
| Commercial customers | Same Dunning and fee, no Paystack link. The email says to pay by EFT with the invoice number as reference | Spec 006 rule. The EFT amount is the total on the reminder |
| Notification switch | Customers who turned off **Payment receipts and reminders** (kind `invoices`, `utils/notification_settings.py`) get no reminder and no Dunning, so no fee they were never told about | Owner decision. The invoice email itself still always sends |
| Email | `templates/emails/payment_reminder.html`, same layout and gradients as the other invoice emails (spec 17c), sent from `utils/payment_reminders.py` with the invoice PDF. The subject says the level. A customer with no email address gets no reminder and no Dunning | One layout. Nothing is recorded as sent that was not |
| Terms | The three invoice emails and the payment message say "Accounts overdue by 14+ days incur a 10% late fee. Service pauses after 30 days overdue." | Owner wording. The text is in the templates, so changing a setting means changing the text |
| Service pause | The Customer gets the standard tag **Service Paused** (Frappe Tags, shown in the Customer list sidebar and filterable) and a comment, when it has a submitted invoice overdue by the pause days. `is_service_paused(customer)` in `utils/service_pause.py` answers for code. The tag is removed, with a comment, when no such invoice is left | Smallest standard option: no custom field, no doctype. Pausing is about the customer, not one subscription. Reminders do not need to be on for it to work, but the switch is the same one |
| Job | One daily job `send_payment_reminders` at 12:00 site time, in the same cron entry as collection, run after it | A card failure on the 12:00 collection is seen the same day |

## Data

New fields on **Paystack Gateway Setting**: `send_payment_reminders` (Check), `first_reminder_days`, `second_reminder_days`, `third_reminder_days` (Int), `late_fee_percent` (Percent), `service_pause_days` (Int). No custom field and no doctype. The tag **Service Paused** is a standard Tag record.

## Phases

### Phase 1: a Dunning is raised on time, with the fee on the third

Build: the settings, `utils/payment_reminders.py` (due invoices, level, fee, create and submit the Dunning, charge-first rule), no email yet. Check automatically: levels at day 3, 7 and 14 and not before; one per run; a paid invoice and a return are skipped; the third carries 10% as fee and the Dunning total is invoice plus fee; the pay link bills the total; a consented card suppresses reminders and a failed charge or no card starts them; the look-back window; the switch off does nothing. Check by hand: a test invoice on `evergro.local` shows a Dunning with the right level and total.

### Phase 2: the reminder email

Build: the template, the send, the notification switch, EFT wording for Commercial, the terms text in the templates. Check automatically: the email has the pay link and the PDF for a link customer; none and the EFT wording for Commercial; the fee is in the third; an opted-out customer and a customer with no email get nothing and no Dunning; a send that fails leaves no Dunning. Check by hand: render the three emails and read them.

### Phase 3: service pause

Build: `utils/service_pause.py`. Check automatically: a customer 30 days overdue is tagged and gets a comment, a second run changes nothing, paying clears the tag, 0 days switches it off, a customer under 30 days is left alone. Check by hand: the tag shows in the Customer list filter on `evergro.local`.

### Phase 4: schedule, docs, rendered emails

Build: the cron hook, README, ARCHITECTURE, change log, rendered emails in Progress. Check automatically: the hook entry and the tree. Check by hand: Scheduled Job Type after migrate.

## Tests

`tests/test_payment_reminders.py`, `tests/test_service_pause.py`, the existing `test_invoice_emails` terms text. Run on `test-paystack.local`.

## Out of scope

- Sales Orders (a Dunning belongs to an invoice) and a reminder for several invoices in one email.
- Interest on overdue invoices.
- Stopping crew visits: the crew app reads `is_service_paused`.
- Closing the pay links of earlier reminders when a later one carries a fee (see Open questions).
- Switching reminders on in production (owner).

## Open questions

1. Paying an earlier reminder's link after the third exists clears the invoice and not the fee. Should a new reminder close the older reminders' open links?
2. A customer who turned off reminders pays no late fee, because no Dunning is raised. Confirm, or the fee should be raised anyway.
3. The pause counts every invoice, whatever the age. Old overdue invoices on production would pause their customers on the first run. Review the overdue list before the switch is ticked.

## Progress

- 2026-12-01: Spec written.
