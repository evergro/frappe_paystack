# 001 Customer emails

Status: Phases 1, 2 and 4 done and merged into `version-15`. Phase 3 (production) runs with the deploy.

## Problem

Staff send invoices by hand. The Paystack link reaches a customer only when someone makes a Payment Request by hand, and ERPNext's Payment Request email can use only `doc` and `payment_url`, so the Evergro templates (which use `{{ customer_name }}`, `{{ grand_total }}`) do not render in it. A customer who pays by EFT or Paystack gets no "we received your money" email. Nobody knows which variables a template can use.

## Goal

1. A submitted Sales Invoice (subscriptions) or Sales Order (once-off jobs for leads) emails the customer once: the document as a PDF and a Paystack link. No bank details.
2. A submitted Payment Entry for EFT, bank transfer or Paystack emails the customer a receipt.
3. Staff edit every email in Desk, in one place each, and an agent can send the same payment email by hand.

## Decisions

| Decision | Choice | Why |
| :--- | :--- | :--- |
| App | `frappe_paystack` | It already owns Payment Requests, checkout and booking a Paystack payment |
| Who sends | ERPNext's own Payment Request email. Submitting a request sends it, attaches the invoice or order PDF in its default print format, and logs it on the document's timeline | Chosen by the owner on 2026-11-30. No sending or rendering code of ours. Staff already send requests this way on production |
| Template | One template, in **Payment Gateway Account → Default Payment Request Message**. It sees `doc` (the Sales Invoice or Sales Order) and `payment_url`, and branches on `doc.doctype` | ERPNext copies this field into each new request's Message. One place to edit, and manual requests get the same email. A Notification cannot attach the invoice PDF (it attaches the Payment Request's own print) |
| Automatic send | A small `on_submit` hook creates and submits the Payment Request after the submit commits, with email on | ERPNext never creates a request on its own. Chosen by the owner |
| Manual send | An agent uses **Create → Payment Request** on the invoice or order. To send again, cancel the open request and create a new one | Standard ERPNext, same template. ERPNext hides Resend Payment Email once a request is Initiated, which a Paystack request is as soon as it has its link |
| Subject | The hook sets `Your invoice from Evergro Landscapers \| <name>` or `Your order from Evergro Landscapers \| <name>` | Chosen by the owner. ERPNext's own subject is `Payment Request for <name>`, which manual requests keep |
| Configuration | Two checkboxes on Paystack Gateway Setting: email a payment request when a Sales Invoice is submitted, and when a Sales Order is submitted | Explicit on/off per document type. The template is no longer named here |
| Pay link | The existing `payment_request_checkout_url()` path. An open request is reused, so a resubmit never makes a second link | Same booking path as today |
| When to send | Enqueued after the submit commits | A mail or gateway error must never stop an invoice from submitting. Failures go to the Error Log on that document |
| Skip | Credit notes, nothing outstanding, no customer email, and subscription invoices a saved card will be charged for | Unchanged. A Sales Order emails every customer, saved card or not |
| Default message | The app ships a default template file (production's "Payment Request" Email Template, with the Evergro email standard). Setup writes it into the gateway account's message only when that message is empty | Never overwrites a message staff edited. Production's placeholder text is replaced by hand in Phase 4 |
| Receipt email | A standard Notification on Payment Entry submit, condition on Receive, Customer and the mode of payment. Staff edit it in Desk | Answered by the owner on 2026-11-30. Same idea as the Payment Request email: standard ERPNext, no sending code |
| Sanitising | Property Setters set **Ignore XSS Filter** on `message` of Payment Gateway Account and Payment Request | Found in Phase 1: Frappe's `sanitize_html` on save moves Jinja tags that sit between table rows and escapes `>`, which breaks the template. Not a custom field; staff write this HTML |

## Data

New fields on **Paystack Gateway Setting**, section "Customer emails":

| Field | Type | Phase |
| :--- | :--- | :--- |
| `email_sales_invoice_payment_request` | Check | 1 |
| `email_sales_order_payment_request` | Check | 1 |

Removed (never on production): `sales_invoice_email_template`, `sales_order_email_template`, the `Invoice - Pay Online` and `Sales Order - Pay Online` Email Templates and their files.

No new doctype. No custom field on a standard doctype. The template lives in the standard field **Payment Gateway Account → message**.

Template variables (ERPNext renders the message with `restrict_globals`):

| Variable | Value |
| :--- | :--- |
| `doc` | The Sales Invoice or Sales Order. `doc.doctype`, `doc.name`, `doc.customer_name`, `doc.items`, and formatted values with `doc.get_formatted("grand_total")` |
| `payment_url` | The Paystack checkout link |

## Phases

### Phase 1: Payment Request email for invoices and orders

Build: the two checkboxes; the `on_submit` hook for Sales Invoice and Sales Order that enqueues `create_payment_request` (skip rules, our subject, email on); the default message file and the setup step that writes it into an empty gateway account message; README section "Customer emails". Delete the Email Template sending code, the two template fields, the two Email Templates, their files and their patch.

Check automatically: tests that submitting an invoice or order makes one submitted Payment Request with our subject and email on; each skip rule; an unticked box makes nothing; a resubmit reuses the open request; the default message renders for an invoice and an order with `doc` and `payment_url` only; setup never overwrites a non-empty message.

Check by hand: on `evergro.local` tick both boxes, submit an invoice and an order, open each Payment Request: subject, rendered message, PDF attachment in the Email Queue, the link opens the checkout. Then **Create → Payment Request** by hand on another invoice: same message.

### Phase 2: Payment received email

Build: a standard Notification "Payment Received - Thank You" on Payment Entry (Submit; condition: Receive, party type Customer, mode of payment in a list written in the condition; to the payment's contact email), using the production template's wording in the Evergro standard layout, created switched off by a patch only when missing.

Check automatically: tests for each mode, a mode not in the list, a Paystack payment booked by the webhook. Check by hand: book an EFT Payment Entry and a Paystack test payment on `evergro.local`, read the Email Queue.

### Phase 4: Easier editing of the payment email (built last)

Asked for by the owner on 2026-11-30, to be built after everything else in `order.md`. Today the template is found only through **Payment Gateway Account → Default Payment Request Message**, a small plain-text box holding about 22 KB of HTML.

Build: an **Edit payment email** button in the Customer Emails section of Paystack Gateway Setting that opens the company's Paystack Payment Gateway Account at that field; a Property Setter that shows **Default Payment Request Message** as a Code field with HTML highlighting (a display change on a standard field, no new field; Code fields are never sanitised).

Check automatically: a test that the Property Setter is in place after setup and that saving the account keeps the template unchanged. Check by hand: on `evergro.local` open Paystack Gateway Setting, click the button, edit the template in the code editor, save, submit an invoice and read the Communication.

### Phase 3: Production

Ask first. Put the template into the production gateway account's Default Payment Request Message, tick the boxes, deploy, submit one real invoice to a staff address.

## Tests

`frappe_paystack/tests/test_customer_emails.py`, run with `bench --site evergro.local run-tests --app frappe_paystack --module frappe_paystack.tests.test_customer_emails`.

## Out of scope

- Our own resend button. ERPNext's **Resend Payment Email** on the request does it.
- Overdue reminders (the `Payment Reminder - Overdue` template).
- Removing bank details from print formats.
- Making the Desk email dialog render the payment template. The dialog is for other emails; payment emails go through a Payment Request.

## Open questions

None.

## Progress

- 2026-11-30: Spec written.
- 2026-11-30: Phase 1 done. `utils/customer_emails.py`, the `sales_invoice_email_template` field, the `Invoice - Pay Online` template (`templates/emails/invoice_pay_online.html`, created by `setup.ensure_email_templates()` on install and by patch `create_email_templates`), README "Customer emails". 14 tests in `test_customer_emails.py` pass, as do `test_events`, `test_payment_gateway` and `test_payment_entry`. Changes from the plan: the template is read straight from the enabled gateway row, because `resolve_paystack_settings()` returns a fixed dict that carries the secret keys; the email goes through `frappe.core.doctype.communication.email.make` so it shows on the invoice timeline like a Desk email; the job runs as the user who submitted (accounts staff, or Administrator for scheduler-made subscription invoices). By hand on `evergro.local`: submitting an invoice made one Payment Request and a Communication with the rendered subject, R 650.00, the Paystack checkout link and the "already paid" line. The send then failed because the dev site has no default outgoing email account, and that failure was logged on the invoice as designed. Known issues on the dev site, which fail the same way on `version-15`: the full suite stops in ERPNext's test records (`Debtors - _TC` is NGN), `test_subscription` needs `custom_visits_per_month` on the test plan, and `test_setup` needs the POS field `request_for_payment`.
- 2026-11-30: Phase 2 done. `sales_order_email_template`, the Sales Order `on_submit` hook through `queue_payment_request_email`, the `Sales Order - Pay Online` template (`templates/emails/sales_order_pay_online.html`), README "Sales Order email". 8 new tests (22 in `test_customer_emails.py`) pass, as do `test_events` and `test_payment_entry`. Changes from the plan: the amount due comes from the existing `api.get_payable_amount()` for both doctypes (outstanding on an invoice, total less advance paid on an order) instead of a new helper; the saved-card skip now checks the doctype, so the owner's "a Sales Order emails every customer" rule is explicit, not a side effect of Sales Order having no `subscription` field; the patch line `create_email_templates` carries a dated comment so sites that ran it in Phase 1 run it again and get the new template. The order template drops the invoice's due date and late-fee terms, because an order has no due date; it keeps the 48-hour reschedule notice. By hand on `evergro.local`: submitting `SAL-ORD-2026-00007` (R 450) made one Payment Request and a Communication with the rendered subject, order and service dates, R 450.00, the "already paid" line and a checkout link that opens for R 450.00; a resend reused the request. The send failed on the missing outgoing email account, logged on the order as in Phase 1. `ruff check` passes on the changed files; `hooks.py` and `setup.py` still have older ruff findings on lines this phase did not touch.
- 2026-11-30: Templates brought to the Evergro email standard, asked for by the owner. The standard is production's "Auto Send Quotation to Contact" notification: items table with header and total rows, "PDF attached" note, closing line, "Warm regards" signature and the full footer with address and social links. `Sales Order - Pay Online` takes its wording from production's "Confirm Schedule" template (title "Confirm Your Service", button "CONFIRM SCHEDULE & PAY") and treats the delivery date as the payment due date, as the owner decided. `Invoice - Pay Online` takes the production "Invoice - To Client" wording and terms. The footer year is rendered, not typed. Both default template tests check the sign-off; 22 tests pass. Production has no Sales Order notification and its Sales Order print format is `Sales Order PD v2` while the doctype has no default print format, so the PDF uses "Standard" until a default is set (Phase 4).
- 2026-11-30: Redesigned with the owner. The Desk email dialog could not render the two Email Templates, because it gives a template only the document's fields and they used `doc`, `payment_url` and `amount` from our code. Instead of fixing that, the owner chose ERPNext's own Payment Request email: one template in the gateway account's Default Payment Request Message, a small hook that creates the request on submit, our subject, and manual sends through Create → Payment Request. Production already sends requests this way by hand (requests 00033 to 00037), with the placeholder message "Please click on the link below to make your payment". The Phase 1 and 2 code on this branch (`9f83d9b`, `de453bb`, `acd03b8`) is replaced in the new Phase 1. The dialog fix is kept in `git stash` only for reference. Phases renumbered: 1 invoice and order, 2 payment received, 3 production.
- 2026-11-30: Phase 1 done on the new design. `utils/customer_emails.py` now only decides and creates the request (`build_payment_request(..., send_email=True, subject=...)`); ERPNext renders and sends. Checkboxes `email_sales_invoice_payment_request` and `email_sales_order_payment_request` replace the template fields. `templates/emails/payment_request_message.html` is production's "Payment Request" Email Template with four edits: order amount due is total less advance paid; an order shows "Payment Due" on the delivery date; the "already paid" line; "order" instead of "quotation" in the PDF note; and its three `> 0` comparisons written as truthiness. Patch `set_payment_request_message` replaces `create_email_templates`. Changes from the plan: the subject uses the document's company, which is "Evergro Landscapers" on production, so it reads as the owner chose; the Ignore XSS Filter Property Setters were added after tests showed sanitising breaks the template (the production template would have broken the same way in a Payment Request). 15 tests in `test_customer_emails.py` pass; with the Property Setters removed 3 fail. `test_events` (21) and `test_payment_entry` (39) pass. `test_api` has 3 errors that fail the same way without this change. By hand on `evergro.local`: one invoice submitted with only the worker running made one request (`ACC-PRQ-2026-00116`); an invoice and an order each produced a request with our subject, the rendered message and a PDF of about 21 KB handed to ERPNext's mail queue; **Create → Payment Request** by hand on another invoice rendered the same message with ERPNext's subject. Real sending fails on the dev site's missing outgoing email account, after the request is saved. Every production Email Template was also run through the Desk email dialog against an invoice and an order: Confirm Schedule, Payment Reminder - Overdue, Payment Request, Service Feedback Request and Welcome New Client fail with `'doc' is undefined`, because the dialog passes only the document's fields. That is production data, outside this spec; reported to the owner.
- 2026-11-30: Owner's check on `evergro.local` found no email in the order's activity. Cause: ERPNext passes `now=True` into `enqueue`, so the email is sent inside the request's submit; with no outgoing account the submit raised after the request was saved, and the job's error handler then committed a submitted request that was never emailed. Fixed: the send runs inside a savepoint and rolls back to it on failure, so no unsent request stays; test `test_failed_send_leaves_no_request_behind` fails without the fix. Dev site now has `mute_emails` and a "Dev Outbox" outgoing account, so the Communication shows in the activity (checked on `SAL-ORD-2026-00010` and `SAL-ORD-2026-00012`). Found while checking: ERPNext v15's Payment Request email loses the PDF. `frappe.attach_print` returns raw bytes and the Email Queue keeps only file and print-format references, so the attachment is dropped. Production's "Payment Request for IN261134" (2026-11-25) went out with no attachment. Open question 2. Duplicate requests on dev invoices came from hand checks that ran the send alongside the background job; cancelled. The four production Email Templates that used `doc.` (Confirm Schedule, Payment Reminder - Overdue, Service Feedback Request, Welcome New Client) were fixed on production with the owner's approval and checked through the Email dialog there; originals in `~/frappe-bench/.claude/backups/2026-11-30-email-templates/`.
- 2026-11-30: Correction, pointed out by the owner: the PDF is not lost. The Email Queue's `attachments` field holds only file and print-format references, but the PDF from `frappe.attach_print` is built into the stored message itself. Checked: production's "Payment Request for IN261134" and "Payment Request for SO261101" carry `IN261134.pdf` and `SO261101.pdf`, and dev's email for `SAL-ORD-2026-00010` carries its PDF. Open question 2 withdrawn; ERPNext's send stays as designed.
- 2026-11-30: Phase 2 done. `setup.ensure_receipt_notification()` and patch `create_receipt_notification` create the Notification "Payment Received - Thank You" switched off, never changing an existing one; message `templates/emails/payment_received.html` (production's "Payment Received - Thank You" wording in the payment email's header, contact block and footer, plus the invoices the payment settles). Changes from the plan: no `payment_received_modes` field, because a Notification condition sees only `doc`; the modes (EFT, Bank Transfer, Paystack) are in the condition, edited in Desk. Created switched off so production sends receipts only once staff switch it on. Production data checked: Bank Transfer 104, Cash 42, EFT 24, Paystack 2, Cheque 1 received payments; about 80% carry a contact email, which ERPNext fills from the contact person; the four webhook-booked Paystack payments have no mode of payment, so they get receipts once spec 004 Phase 4 sets it. Tests use realistic bank deposits, as the owner asked: an invoice paid through ERPNext's `get_payment_entry` (Create → Payment) into the bank account with a bank reference and the customer's contact. 5 new tests (EFT, Bank Transfer and Paystack get a receipt; Cash none; no contact email none; switched off none; setup keeps edits and creates it off); 21 pass, with `test_payment_entry` (39) and `test_events` (21). By hand on `evergro.local` with the Notification switched on: a Bank Transfer payment `ACC-PAY-2026-00062` for `ACC-SINV-2026-00115` logged the receipt to the customer's contact email in the payment's activity; a Cash payment `ACC-PAY-2026-00063` got none.
- 2026-11-30: Owner asked for a Google review button on the receipt. Added **Leave a Google review** linking to `https://g.page/r/CfVHT0_brpCKEBM/review`, written in the message like the phone number and address, because a Notification's Jinja has no database access and `frappe_paystack` must not depend on the portal's `Company.custom_google_review_url`. Two fixes found while checking it on `evergro.local`: the invoice and order job now re-checks the skip rules when it runs, so a document paid between submit and job gets no request (it logged "Payment Entry is already created"; test `test_document_paid_before_the_job_runs_is_skipped` fails without the fix); and the receipt tests no longer change the site's own Notification (one deleted and re-created it, another left it switched off) — the setup test uses a throwaway name and the on/off switch is restored with a commit. 22 tests pass and leave the site's receipt setting as found, on or off. By hand: `ACC-PAY-2026-00066` for `ACC-SINV-2026-00119`, made with Create → Payment, shows the receipt with the button in its Desk activity.
- 2026-11-30: Phase 3 started. Squash merged into local `version-15` as `7e07851`, after 22 email, 21 events and 39 payment entry tests passed on the merged code. Pushing the branch failed (no GitHub credentials here), so the owner pushes `version-15`. Repo check, asked by the owner: GitHub's default branch is `version-15` and has specs 002 to 005; there is no `main` branch locally or on GitHub; every other branch's work is already in `version-15` (`docs/004`, `fix/subscription-checkout-guest`, `feat/009-portal-checkout` by content; `feat/summer-special` is an older draft whose pages are in `version-15`). On deploy, migrate runs `set_payment_request_message` (production's account still holds ERPNext's placeholder, so it gets the template) and `create_receipt_notification` (switched off). The two checkboxes default off, so nothing is emailed until staff tick them.
- 2026-12-01: Phase 4 done on `feat/001-phase-4-edit-payment-email`. Setup `ensure_message_is_code_editor()` (also patch `show_payment_message_in_code_editor`) adds Property Setters on Payment Gateway Account `message`: fieldtype Code, options HTML. `ignore_xss_filter` stays. The **Edit payment email** button (`paystack_gateway_setting.js`) looks up the Paystack account for the setting's company and opens it. Changes from the plan: the smallest version, so the button opens the form and does not scroll to the field (the message sits directly under the Payment Request Message heading, no section to open). One new test; 25 tests in `test_customer_emails.py` pass on `test-paystack.local`. Production: the patch runs on migrate, no hand step.
