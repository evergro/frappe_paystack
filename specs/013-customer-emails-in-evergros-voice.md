# 013 Customer emails in Evergro's voice

Status: In progress on `fix/payment-reminders-and-late-fee`. Owner request of 2026-12-22. Follows `.claude/status/voice-guide.md` including its "Owner decisions".

## Problem

The paystack emails say "Dear", "prompt settlement" and "Your first cut is on us!" on any discount, print amounts as `R1,250.00` and dates as `22-11-2026`, show internal names ("Subscription", "Sales Invoice"), hard-code 48 hours, 14 days and 10% in the terms, and carry subjects without a reference ("Payment Received, Thank You | PAY-1", "Your invoice from X | IN1").

## Goal

Every customer email reads professional and warm, from "your friendly neighbourhood landscaper", and every subject names Evergro Landscapers and the invoice, receipt or order number.

## Decisions

| # | Decision | Choice |
| :--- | :--- | :--- |
| 1 | Subject | `Evergro Landscapers: Invoice IN261214 for your yard` (property for a commercial customer). Reminders: `... Invoice X is overdue`, `... is still unpaid`, `... Late fee added to invoice X`, `... Invoice X-1 replaces X, with a late fee`. Receipt: `... Receipt PAY-1 for your payment`. Card notice: `... We will charge your card for X`. Refund and POS link also carry the company and the number |
| 2 | Words in code | `utils/email_text.py`: `paystack_money` (R1 250,00, no-break space, other currencies keep the site format), `paystack_date` (Tuesday 5 January), `paystack_greeting` (Hi Thandi, a business gets its contact person or Hi there), `paystack_place`, `paystack_terms`, `paystack_is_first_cut`. Registered as Jinja methods, so Desk templates use them too |
| 3 | Terms | One partial, `templates/emails/terms.html`, from the settings: the late fee days and percent, the hold days, and the reschedule hours only when the portal setting exists |
| 4 | First cut | Said only on a plan's first invoice with a discount on its lines |
| 5 | Receipt | No always-on review block. The portal's `get_review_ask` is used when it exists |
| 6 | Amount | The amount still owed, never the grand total |
| 7 | Records | A patch rewrites a Notification, Email Template or gateway message only when it still holds a version this app shipped before (hash list in `shipped_email_versions.json`) or an earlier subject. Edited records are kept and named in the deploy log. `setup.apply_default_payment_request_message()` replaces a gateway message on request |
| 8 | Layout | Each body has its own Evergro header and footer or neither (portal spec 068 wraps the rest). Tested |

## Phases

One phase: helpers, templates, subjects, patch, tests. Checked by `test_email_text`, `test_email_markers`, the email test modules, and the rendered texts of every email on `evergro.local`.

## Out of scope

Item names ("Biweekly" in titles, "every two weeks" in sentences are data on the Items and plans); the production Email Templates and Notifications this app does not own; WhatsApp.

## Open questions

1. The phone and email in the "Questions" block are still written in the templates (Evergro facts belong in data). Kept as they were.
2. A gateway message edited on a site is never replaced by the patch. Safer default kept.

## Progress

- 2026-12-22: Built. Emails rendered on `evergro.local`.
