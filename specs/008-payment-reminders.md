# 008 Payment reminders, a late fee and a service pause

Status: Built on `feat/008-payment-reminders`, merged into `version-15` with one commit. Waits for the owner's push and deploy.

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
| Notification switch | Customers who turned off **Payment receipts and reminders** (kind `invoices`, `utils/notification_settings.py`) get the Dunning raised and submitted, with the fee on the third, but no email and no pay link | Owner, 2026-12-01 (answer 2): the fee applies anyway. The invoice email and the portal still show what is owed |
| Older reminder links | A new reminder deletes the unpaid Payment Logs of the invoice's earlier Dunnings (`close_earlier_links`, using `stale_links.delete_unpaid_logs`). A log holding money, or one Paystack has a payment for, is kept. A Dunning link has no Payment Request to cancel | Owner, 2026-12-01 (answer 1): only the newest link works, so the fee cannot be skipped. The invoice's own submit-time link is not touched |
| Email | `templates/emails/payment_reminder.html`, same layout and gradients as the other invoice emails (spec 17c), sent from `utils/payment_reminders.py` with the invoice PDF. The subject says the level. A customer with no email address gets no reminder and no Dunning | One layout. Nothing is recorded as sent that was not |
| Terms | The three invoice emails and the payment message say "Accounts overdue by 14+ days incur a 10% late fee. Service pauses after 30 days overdue." | Owner wording. The text is in the templates, so changing a setting means changing the text |
| Service pause | The Customer gets the standard tag **Service Paused** (Frappe Tags, shown in the Customer list sidebar and filterable) and a comment, when it has a submitted invoice overdue by the pause days. `is_service_paused(customer)` in `utils/service_pause.py` answers for code. The tag is removed, with a comment, when no such invoice is left | Smallest standard option: no custom field, no doctype. Pausing is about the customer, not one subscription. Reminders do not need to be on for it to work, but the switch is the same one |
| Job | `send_payment_reminders` is called at the end of `collect_subscription_payments` (12:00 site time), after the subscription and overdue charges, not as a second cron entry | Two cron entries run as separate jobs in no fixed order. One call after the charges means a card declined at noon is reminded about at noon |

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

Build: the call from the noon collection, README, ARCHITECTURE, change log, rendered emails in Progress. Check automatically: the collection calls the charges first and the reminders second. Check by hand: raise one reminder on `evergro.local` with the mail mocked.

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
- 2026-12-01: Phase 1 done (`d45b0ed`): settings, `utils/payment_reminders.py`, 22 tests. Changes from the plan: none. An older test (spec 007) leaves `collection_lookback_days` at 30 on the shared test gateway, so the look-back test sets it itself.
- 2026-12-01: Phase 2 done: `templates/emails/payment_reminder.html` (extends `invoice_layout.html`, which gained a `title` block), `render_reminder`, `send_reminder`, the notification switch and the terms text in the four templates. Changes from the plan: the reminder is sent inside the same savepoint as the Dunning, so a mail failure leaves no Dunning. 10 more tests. The test site has no gateway secret, so the tests patch the settings lookup the checkout link needs.
- 2026-12-01: Phase 3 done: `utils/service_pause.py` (tag `Service Paused` through Frappe's `add_tag` and `remove_tag`). 8 tests in `test_service_pause.py`.
- 2026-12-01: Phase 4 done. Changes from the plan: no new cron entry (see the Job decision). `test-paystack.local`: `test_payment_reminders` 32, `test_service_pause` 8, `test_invoice_emails` 34 and `test_customer_emails` 27 pass. By hand on `evergro.local` (mail mocked, then rolled back): `remind_invoice` on `ACC-SINV-2026-00215` (R800, 22 days overdue) raised Dunning `DUNN-12-26-00001`, level 1, Unresolved, total R800.00, and its email had the pay link.
- Production after deploy (owner): (1) the deploy migrates the new fields. Reminders are **off**: tick **Send Payment Reminders** on the enabled Paystack Gateway Setting only after step 2. (2) Staff list the old balances in Accounts Receivable and settle them **before** ticking **Send Payment Reminders**: customers with an invoice overdue by 30 days or more (any age) are tagged **Service Paused** at the next noon, and invoices 3 to 60 days overdue get a reminder each day, one level a day. (3) Check the Company's **Default Income Account** (the late fee is booked there). (4) Production's Payment Gateway Account message and the Notification **Payment Received - Thank You** are not overwritten: paste the new terms sentence ("Accounts overdue by 14+ days incur a 10% late fee. Service pauses after 30 days overdue.") into the message by hand. (5) Nothing else: the job rides the 12:00 collection.

### Rendered emails

Rendered on `evergro.local` for `ACC-SINV-2026-00213` (R619.00, subscription invoice) with the due date moved back in memory only, and nothing sent. The header and footer (logo, signature, address, social links) are the same as the other invoice emails and left out. The fee figures are from that sample (10% of R619.35 is R61.90).

**Email 1, first reminder (3 days overdue, pay link). Subject: `Reminder: invoice ACC-SINV-2026-00213 is overdue | Evergro`:**

```
Professional Landscaping and Lawn Care
Payment Reminder ⏰
Dear E2E Other Customer,
This is a friendly reminder that your invoice below is 3 days overdue. If you have already paid, thank you, and please ignore this email.
Invoice Summary
Invoice Number: ACC-SINV-2026-00213
Invoice Date: 29-11-2026
Subscription: ACC-SUB-2026-00010
Amount Due: R619.00
Due Date: 28-11-2026
Services Rendered
Item
Amount
Garden Care
R619.35
TOTAL
R619.35
💳 Secure Payment
Click below to open the secure checkout and pay R619.00.
PAY NOW [https://erp.landscapers.evergro.co.za/paystack-checkout/EXAMPLE]
Secure online payment. If you have already paid, please ignore this email.
📎 Your detailed invoice is attached to this email as a PDF
Questions About Your Invoice?
WhatsApp: 082 925 4447 [https://wa.me/27829254447]
Email: hello@landscapers.evergro.co.za [mailto:hello@landscapers.evergro.co.za]
Terms & Conditions: Payment is due by the date specified. A 48-hour notice is required to reschedule services. Accounts overdue by 14+ days incur a 10% late fee. Service pauses after 30 days overdue.
Thank you for your continued trust in Evergro Landscapers. We appreciate your business! 🌱
```

**Email 2, second reminder (7 days overdue, pay link). Subject: `Second reminder: invoice ACC-SINV-2026-00213 is overdue | Evergro`.** Same as email 1 except the introduction:

```
Your invoice below is now 7 days overdue. Please pay it as soon as you can. A 10% late fee is added to an invoice that is still unpaid 14 days after its due date.
```

**Email 3, third reminder (14 days overdue, pay link). Subject: `Final reminder: invoice ACC-SINV-2026-00213 is overdue and a late fee applies | Evergro`.** Same layout, with this introduction, the fee box before the payment block, and the total in the summary and the checkout line:

```
Your invoice below is now 14 days overdue, so a late fee of 10% has been added. Please pay today. Our service pauses when an invoice is 30 days overdue.
Amount Due: R680.90
Late fee (10%): R61.90
Total to pay: R680.90
💳 Secure Payment
Click below to open the secure checkout and pay R680.90.
PAY NOW [https://erp.landscapers.evergro.co.za/paystack-checkout/EXAMPLE]
```

**Email 4, third reminder for a Commercial customer (EFT, no link).** Same as email 3 with the payment block and the first terms sentence replaced:

```
🏦 Pay by EFT
Please pay R680.90 by EFT and use your invoice number, ACC-SINV-2026-00213, as the payment reference.
If you have already paid, please ignore this email.
Terms & Conditions: Payment is due by the date specified via EFT – please use your invoice number as reference. A 48-hour notice is required to reschedule services. Accounts overdue by 14+ days incur a 10% late fee. Service pauses after 30 days overdue.
```
- 2026-12-01: Owner answers applied on `fix/008-owner-answers`. (1) `close_earlier_links` in `utils/payment_reminders.py` deletes the unpaid Payment Logs of earlier reminders when a new one is raised; 3 tests (deleted, kept when Paystack holds a payment, never a log with `amount_paid`). (2) A customer who switched reminders off gets the Dunning and the fee but no email; the test now checks level 3 with fee 100 and no mail. (3) Production step 2 reworded above. (4) See below. 35 tests in `test_payment_reminders` pass.

### Commercial fee (EFT)

A Commercial customer pays the invoice by EFT, so the late fee stays open on the third Dunning (status Unresolved). Staff then do one of two things in Desk. To **waive** the fee, cancel the Dunning (Dunning > Menu > Cancel). To **book** it, once the money is in: open the Dunning and use **Create > Payment Entry** (or add a Payment Entry for the customer with a deduction row on the Dunning's income account for the fee, referencing the Dunning); ERPNext then marks the Dunning Resolved. Paying the invoice alone resolves nothing for the fee.
