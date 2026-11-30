# 006 Charge only with consent, and every invoice emails

Status: Built on `feat/006-consent-and-invoice-emails`, merged into `version-15` with one commit. Waits for the owner's push and deploy. Not yet checked: a real auto-charge at 12:00 (dev has no consented test card).

## Problem

Found on production on 1 December 2026:

1. `usable_authorizations` keeps a saved card when it is active, reusable and not expired. It never asks whether the customer agreed to recurring charges. A card saved while paying one invoice (`save_card = 1`, `recurring_consent = 0`) was treated as chargeable for a subscription invoice. `is_collected_by_saved_card` then returned True, the customer got no payment email, and the card would have been charged without consent. Consent lives only on the Paystack Payment Log (`recurring_consent`, `consent_at`, `consent_text`, set by `record_consent`). `capture_authorization` never copies it to the card.
2. `collect_subscription_payments` runs in `daily_long` at about 00:00:27. ERPNext's subscription job raises invoices at about 00:00:46. Collection runs before the invoices exist, so a card is charged a day late.
3. A customer whose invoice will be collected from a card gets no email at all, so the first they hear of the charge is the bank statement.
4. Commercial customers (companies, body corporates) pay by EFT. They must not get a Paystack link, but they must get their invoice. The old way was the Notification **Auto Send Invoice to Contact**, which is disabled on production.

## Goal

- A subscription invoice is charged to a saved card only when the customer ticked the recurring-charge consent for that card.
- Collection runs at 12:00 site time (Africa/Johannesburg), after ERPNext has raised the day's invoices.
- Every submitted invoice emails the customer, and which email depends on who they are:
  - **Link** (default): the existing pay-link email with a Payment Request (spec 001).
  - **Card notice**: the customer has a consented saved card and the invoice will be auto-charged. Same look as the pay-link email, no Pay Now block, no Payment Request. It says which card is charged, how much and when.
  - **Plain invoice**: the customer is in a Commercial Customer Group. No Paystack link and no Payment Request. The invoice PDF is attached and the text says to pay by EFT.

## Decisions

| Decision | Choice | Why |
| :--- | :--- | :--- |
| Where consent lives | Three fields on **Paystack Customer Authorization**: `recurring_consent`, `consent_at`, `consent_text`. `capture_authorization` copies them from the log. The log keeps its copy as the record of what the customer ticked | The card is what gets charged, so the card answers "may I charge this?". One owner for the answer: the authorization. The log is history |
| Consent is never lost | A later one-off save of the same card (same signature) does not clear the consent on it | A customer who agreed once still agrees. Only a new tick can add consent, nothing removes it here |
| Filter | `usable_authorizations(customer, company, has_recurring_consent=False)`. Collection and the "card will be charged" test pass True. The saved-card picker on the checkout page and the portal list keep passing nothing | A one-off payment may still use any saved card. Only an unattended charge needs consent |
| Cards added by the portal's card check | Carry no recurring consent today (the page says "keep it for your invoices" and no box is ticked), so they are not auto-charged until the customer ticks consent on a subscription pay link | Stated as written by the owner: auto-charge only with recurring consent. See Open questions |
| Backfill | Patch `backfill_authorization_consent`. A customer's cards get consent from their payment logs only when the customer has a captured log with `recurring_consent = 1` and no captured card-saving log without it. A mixed history cannot say which card was consented, so those cards stay unconsented and the patch counts them in its log line | Wrong in the safe direction: the customer gets a pay link instead of an unconsented charge. Safe to run twice: it only sets consent on a card that has none and never removes it |
| Collection time | Cron `0 12 * * *` (site time, Africa/Johannesburg on dev and production), in place of `daily_long`. The hour is the constant `COLLECTION_HOUR` in `utils/subscription.py`, also used in the card notice text, and a test checks the hook against it | The ERPNext job finishes minutes after midnight. A fixed hour is easy to explain to a customer. The daily reconciliation and link clean-up stay in `daily_long` |
| Charge date in the notice | The due date, or the next 12:00 when the due date has already passed (submitted today after 12:00 or late) | Never promise a time that has gone |
| Card notice | Sent when the invoice is submitted, queued after commit like the pay-link email, deduplicated by a job id. No Payment Request is made | A Payment Request would create a pay link and a second way to pay the same invoice |
| Switch | The existing checkbox **Email a Payment Request When a Sales Invoice Is Submitted** switches all three emails. Its label and description say so | One switch, one place. An office that switches invoices off gets no invoice email of any kind |
| Commercial groups | New table field **Commercial Customer Groups** (Table MultiSelect of Customer Group) on Paystack Gateway Setting, with the child doctype **Paystack Customer Group**. A customer in a listed group or any group below it is commercial | Not hard-coded. The Customer Group tree has Commercial on production. Standard Table MultiSelect |
| Commercial Sales Orders | No payment email. They are not sent a link either | The old Notification covered invoices only. A commercial order is agreed with the office |
| Plain invoice text | Reproduces the production Notification **Auto Send Invoice to Contact**: subject `Your Invoice from Evergro Landscapers | <invoice>`, the header, invoice summary, services table, PDF note, questions and terms (EFT, invoice number as reference). Recipient is the invoice's contact email, else the customer's email | The owner asked for the old email back, from the app and not by enabling the Notification |
| Sender wording | The three emails are built in `utils/invoice_emails.py` from files in `templates/emails/`. The pay-link message stays the Payment Gateway Account's field | The card notice and plain invoice are not Payment Requests, so ERPNext's message field cannot carry them |
| Staff-edited message | App files never overwrite a Payment Gateway Account message staff have edited (the existing `ensure_payment_request_message` rule) | Production's was edited by hand |
| Discount banner | No email says "first cut is on us" unless an item or the document has a real positive discount (already in `version-15`, `5cc530e`) | A negative item discount from a rate above the price list is not a discount |

## Data

- Paystack Customer Authorization: `recurring_consent` (Check, read only, default 0), `consent_at` (Datetime, read only), `consent_text` (Small Text, read only). Same field names as the log, so the copy is one line per field.
- Paystack Customer Group: child table, one Link field `customer_group` (Customer Group).
- Paystack Gateway Setting: `commercial_customer_groups`, Table MultiSelect of Paystack Customer Group.

No other doctype or custom field.

## Phases

### Phase 1: consent on the card, and only consented cards are charged

Build: the three authorization fields; `capture_authorization` copies consent from the log when `recurring_consent` is set and never clears it; `usable_authorizations` takes `has_recurring_consent`; `collectable_card` passes True; the patch.

Check automatically (`test_saved_cards.py`, `test_subscription.py`, `test_customer_emails.py`, a new `test_consent_backfill.py`):

- A card captured from a log with consent has consent, the text and the time.
- A card captured from a one-off log has none.
- A one-off save of a consented card keeps its consent.
- `collectable_card`, `collect_invoice` and `is_collected_by_saved_card` ignore an unconsented card; a one-off payment can still pick it in the saved-card picker.
- The patch: consents a customer with only consented logs, leaves a mixed customer alone, leaves a customer with no consenting log alone, and a second run changes nothing.

Check by hand: on `evergro.local`, an invoice with an unconsented card gets the pay-link email, with a consented card gets no pay link.

### Phase 2: collect at 12:00

Build: `hooks.py` cron entry `0 12 * * *` for `collect_subscription_payments`, removed from `daily_long`; `COLLECTION_HOUR`; README and change log.

Check automatically: the hook runs the job only in the cron entry, the entry's hour is `COLLECTION_HOUR`, and the job is no longer in `daily_long`.

Check by hand: after `bench migrate`, **Scheduled Job Type** shows the job with cron `0 12 * * *` and none as Daily Long.

### Phase 3: card notice

Build: `templates/emails/invoice_card_notice.html`, `utils/invoice_emails.py` (which email, render, send), the dispatch in `queue_payment_request_email`.

Check automatically: the notice text names the card's last four digits, amount, charge date and 12:00; it has no "Pay Now", no link and no authorization code; it has the PDF note, questions and terms; no Payment Request exists for the invoice; the email is sent with the PDF attached; no "first cut is on us" without a real discount.

Check by hand: submit a subscription invoice for a customer with a consented test card and read the email in the Email Queue.

### Phase 4: commercial customers

Build: the child doctype and setting field, `templates/emails/invoice_plain.html`, `is_commercial`, dispatch.

Check automatically: a commercial customer (and one in a child group) gets the plain invoice with the PDF and no payment link, no Payment Request; a non-commercial customer is unaffected; a commercial Sales Order gets nothing; the groups are read from the setting, not from code.

Check by hand: put a test customer in Commercial, submit an invoice, read the email.

### Phase 5: docs and rendered emails

Build: README Customer emails and Subscriptions sections, ARCHITECTURE, change log, the three rendered emails pasted in Progress.

## Tests

- `ruff check` and `ruff format` on changed Python (the repo's lint is isort, black, flake8; run them too).
- `test-paystack.local`, module by module.

## Out of scope

- Telling a customer their card was declined, and payment reminders (order item 11).
- Changing the card notice when the customer removes the card after it was sent.
- A button for a customer to change card from the notice. The notice tells them to message the office or open the portal.
- Switching auto-charge back on in production (owner step, below).
- Backfilling card-level consent where a customer's history is mixed.

## Open questions

1. A card added from the portal's card check page has no consent tick, so under this spec it is not auto-charged. Portal spec 016 sells the billing day on a saved card. Does the card check page need the same consent box and wording as the subscription pay link? Until the owner answers, such customers get a pay-link email, never an unconsented charge.

## After deploy (production, owner)

1. Auto-charge is **paused** on production. Leave it paused until this is deployed and the steps below are done, then tick **Auto Charge Subscription Invoices** on the enabled Paystack Gateway Setting.
2. The deploy runs the patch `backfill_authorization_consent` and creates the new fields. Read its line in the `create-site` log: how many cards it consented and how many it left.
3. On Paystack Gateway Setting, add **Commercial** to **Commercial Customer Groups**.
4. Production's Payment Gateway Account message was edited by hand and is not overwritten. If staff want the latest pay-link wording (and the free-first-cut fix, `5cc530e`), copy it from `templates/emails/payment_request_message.html` by hand.
5. The Notification **Auto Send Invoice to Contact** stays disabled. Enabling it would send commercial customers two emails.
6. Check the Scheduled Job Type list: the collection job shows cron `0 12 * * *`.

## Progress

- 2026-12-01: Spec written.
- 2026-12-01: Phase 1 done (`c3c8b3c`). Consent fields on the authorization, `capture_authorization` copies them (`apply_consent`), `usable_authorizations(has_recurring_consent=True)` for collection, patch `backfill_authorization_consent` (logic in `utils/authorization_consent.py`). Changed from the plan: the patch rule is per customer (all captured card-saving logs must carry consent) because a log does not say which card it saved, so a card cannot be matched to a log. On `evergro.local` the patch ran and found no consenting logs (78 cards, none consented).
- 2026-12-01: Phase 2 done (`3247f95`). Cron `0 12 * * *` in `hooks.py`; after `bench migrate` Scheduled Job Type shows Cron `0 12 * * *` on `evergro.local` and `test-paystack.local` (Frappe's job sync updates the existing row by method, so no patch was needed). Production's timezone is Africa/Johannesburg (read only). Also added three stale patches to `LATER_PATCHES` in `test_migration.py` (two were already failing for the same reason).
- 2026-12-01: Phases 3 and 4 built together (`214c5cd`) because the card notice and the plain invoice share one layout, `invoice_layout.html`. Changed from the plan: `get_email_kind` in `customer_emails.py` decides the email for every document (replacing the yes/no `is_payment_request_email_due`, which stays as `kind == payment link`); a commercial customer is also excluded from auto-charge in `collectable_card`, so a commercial customer with a consented card never gets charged without a notice. The plain invoice uses the same subject as the link email (`Your invoice from <company> | <invoice>`; the old Notification had `Evergro Landscapers` and a capital I) and the default outgoing account.
- 2026-12-01: Tests on `test-paystack.local`: `test_invoice_emails` 26 pass, `test_consent_backfill` 6 pass, `test_customer_emails` 24 pass, `test_migration` 1 failure (`remove_all_unpaid_links`, there before this spec). `test_subscription` (34 tests) and `test_saved_cards` (49) show the same errors as before this spec (3 errors and 1 failure; 9 errors): the test site has no gateway secret key for tests that charge a card. I checked each by stashing my work and getting the same counts. The charge path itself is therefore not exercised by a passing test on dev. `test_payment_gateway` (3 errors) and `test_stale_links` (8 errors) also match the baseline.
- 2026-12-01: Rendered on `evergro.local` for invoice `ACC-SINV-2026-00213` (a subscription invoice, R619.00), read only. The header and footer (Evergro logo, signature, address, social links) are the same in all three and left out. The sample's due date is in the past; a real notice shows the next 12:00.

**Email 1, the payment link (unchanged wording):**

```
Professional Landscaping and Lawn Care
Invoice 📄
Dear E2E Other Customer,
Thank you for choosing Evergro Landscapers for your landscaping needs. Please find your invoice below.
Invoice Summary
Invoice Number: ACC-SINV-2026-00213
Invoice Date: 29-11-2026
Subscription: ACC-SUB-2026-00010
Amount Due: R619.00
Due Date: 30-11-2026
Services Rendered
Item
Amount
Garden Care
R619.35
TOTAL
R619.35
💳 Secure Payment
Click below to open the secure checkout and complete your payment.
PAY NOW [https://erp.landscapers.evergro.co.za/paystack-checkout/EXAMPLE]
Secure online payment. If you have already paid, please ignore this email.
📎 Your detailed invoice is attached to this email as a PDF
Questions About Your Invoice?
WhatsApp: 082 925 4447 [https://wa.me/27829254447]
Email: hello@landscapers.evergro.co.za [mailto:hello@landscapers.evergro.co.za]
Terms & Conditions: Payment is due by the date specified. A 48-hour notice is required to reschedule services. Accounts overdue by 14+ days may incur a 10% late fee.
Thank you for your continued trust in Evergro Landscapers. We appreciate your business! 🌱
```

**Email 2, the card notice:**

```
Professional Landscaping and Lawn Care
Invoice 📄
Dear E2E Other Customer,
Thank you for choosing Evergro Landscapers for your lawn and garden maintenance. Please find your invoice below.
There is nothing for you to pay by hand: we will charge your card for this invoice.
Invoice Summary
Invoice Number: ACC-SINV-2026-00213
Invoice Date: 29-11-2026
Subscription: ACC-SUB-2026-00010
Amount Due: R619.00
Due Date: 30-11-2026
Services Rendered
Item
Amount
Garden Care
R619.35
TOTAL
R619.35
💳 Automatic Card Payment
Your Visa card ending 4081 will be charged R619.00 on 30-11-2026 at 12:00.
Want us to use a different card, or have a question about this charge? Please contact us before then, using the details below.
📎 Your detailed invoice is attached to this email as a PDF
Questions About Your Invoice?
WhatsApp: 082 925 4447 [https://wa.me/27829254447]
Email: hello@landscapers.evergro.co.za [mailto:hello@landscapers.evergro.co.za]
Terms & Conditions: Your card is charged on the date shown above. A 48-hour notice is required to reschedule services. Accounts overdue by 14+ days may incur a 10% late fee.
Thank you for your continued trust in Evergro Landscapers. We appreciate your business! 🌱
```

**Email 3, the plain invoice for Commercial customers:**

```
Professional Landscaping and Lawn Care
Invoice 📄
Dear E2E Other Customer,
Thank you for choosing Evergro Landscapers for your landscaping needs. Please find your invoice below.
Invoice Summary
Invoice Number: ACC-SINV-2026-00213
Invoice Date: 29-11-2026
Subscription: ACC-SUB-2026-00010
Amount Due: R619.00
Due Date: 30-11-2026
Services Rendered
Item
Amount
Garden Care
R619.35
TOTAL
R619.35
📎 Your detailed invoice is attached to this email as a PDF
Questions About Your Invoice?
WhatsApp: 082 925 4447 [https://wa.me/27829254447]
Email: hello@landscapers.evergro.co.za [mailto:hello@landscapers.evergro.co.za]
Terms & Conditions: Payment is due by the date specified via EFT – please use your invoice number as reference. A 48-hour notice is required to reschedule services. Accounts overdue by 14+ days may incur a 10% late fee.
Thank you for your continued trust in Evergro Landscapers. We appreciate your business! 🌱
```
- 2026-12-01: Email dark mode (order item 17c, `fix/17c-email-dark-mode`). In `payment_request_message.html`, `payment_received.html`, `invoice_layout.html` and `invoice_card_notice.html` (`invoice_plain.html` extends the layout and has no background of its own) every `background-color: X;` is now followed by `background-image: linear-gradient(X, X);`, so the Gmail app's dark mode does not recolour it. Test: `test_invoice_emails.py` checks every colour in all five templates and the rendered card notice and plain invoice; 3 of the 4 new tests fail without the template change. `test_customer_emails` (25) and `test_invoice_emails` (29) pass. **Production steps after deploy (staff, by hand, the files do not overwrite staff-edited copies):** (1) in Desk open **Payment Gateway Account -> Paystack -> Default Payment Request Message** (or **Edit payment email** on Paystack Gateway Setting) and (2) the Notification **Payment Received - Thank You**, message. In both, put `background-image: linear-gradient(X, X);` straight after each `background-color: X;`, for X in `#073b24`, `#e5d403`, `#f0f7ee`, `#e8f5e9`, `#fff9d9`, `#f4f7f3`, `#f5f5f5`, `#f9f9f9` and `#ffffff` (the colour in the gradient is the same as the one before it). Easiest: replace the whole message with the file from `frappe_paystack/templates/emails/payment_request_message.html` or `payment_received.html`, if staff made no other edit; the Notification's subject and recipients are not in the file. Then send a test invoice to a staff address and check it in the Gmail app in dark mode.
- 2026-12-01: Customer notification settings (portal spec 018). `utils/notification_settings.py`, `get_email_kind` skips the link and plain invoice for an opt-out, the card notice is always sent, a Payment Entry `before_submit` hook flags opt-outs and the receipt condition reads the flag (patch `receipt_obeys_notification_settings`). **Production step after deploy:** if staff edited the Notification **Payment Received - Thank You** condition, append ` and not doc.flags.is_receipt_opted_out` by hand (an unedited condition is updated by the patch).
- 2026-12-01: Decisions for senders and the customer's notification settings (copied from portal spec 018, with the owner's answer of the same day). Kinds are spec 011's five; the switch **Invoices and payments** is the `invoices` kind. **Always sent:** the invoice email itself (payment link, or the plain invoice for Commercial customers), because the terms rely on the customer receiving it; the card notice and the pre-charge notice, because they tell the customer about a charge; the Portal Invite and password reset, because they give access. **Obeys the switch:** the payment receipt (Notification "Payment Received - Thank You") and, later, reminders. `frappe_paystack` asks `utils/notification_settings.is_email_allowed`, which finds the portal's `portal.services.notifications.is_message_allowed` by name and allows everything when the portal is not installed. The receipt condition ends with `and not doc.flags.is_receipt_opted_out`, set by a Payment Entry `before_submit` hook; patch `receipt_obeys_notification_settings` adds the clause only to the shipped condition. Production: append that clause by hand if staff edited the condition. The first cut of this work also skipped the link and plain invoice for an opt-out (`0e796db`); the owner reversed that and it is removed.

