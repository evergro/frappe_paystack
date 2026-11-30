# 001 Customer emails from Email Templates

Status: Phases 1 and 2 done, Phase 3 next

## Problem

Staff send invoices by hand. The Paystack link reaches a customer only when someone makes a Payment Request by hand, and ERPNext's Payment Request email can use only `doc` and `payment_url`, so the Evergro templates (which use `{{ customer_name }}`, `{{ grand_total }}`) do not render in it. A customer who pays by EFT or Paystack gets no "we received your money" email. Nobody knows which variables a template can use.

## Goal

1. A submitted Sales Invoice (subscriptions) or Sales Order (once-off jobs for leads) emails the customer once: the document as a PDF and a Paystack link. No bank details.
2. A submitted Payment Entry for EFT, bank transfer or Paystack emails the customer a receipt.
3. Every email is an Email Template that staff edit in Desk, and the README lists the variables each one can use.

## Decisions

| Decision | Choice | Why |
| :--- | :--- | :--- |
| App | `frappe_paystack` | It already owns Payment Requests, checkout and booking a Paystack payment |
| Pay link | A Payment Request made with the existing `payment_request_checkout_url()` | It reuses an open request, so a resend never makes a second one, and the webhook books the payment the same way as today |
| Who sends | This app sends with `frappe.sendmail`. The Payment Request is created with `mute_email` | ERPNext's request email gives the template only `doc` and `payment_url` and attaches the PDF without our control |
| Template context | Every field of the document at the top level, plus `doc`, plus the extras listed under Data | The existing Evergro templates already use top-level fields (the Desk email dialog renders that way), so they keep working |
| Configuration | Link fields to Email Template on Paystack Gateway Setting. An empty link turns that email off | Explicit, per company, no hard-coded names |
| Receipt modes | A Small Text list of Mode of Payment names on Paystack Gateway Setting, one per line | Same pattern as `allowed_webhook_ips`. No new child doctype |
| When to send | Enqueued after the submit commits | A mail or gateway error must never stop an invoice from submitting. Failures go to the Error Log on that document |
| Skip | Credit notes, nothing outstanding, no customer email, and subscription invoices a saved card will be charged for | Chosen by the owner. "Charged automatically" is the existing rule in `utils/subscription.py`: gateway has `auto_charge_subscriptions`, invoice has a subscription, customer has a usable saved card |
| Sales Order skip | A Sales Order emails every customer, saved card or not | Answered by the owner: Evergro may charge a saved card only for subscription invoices |
| Already paid | The invoice template says "If you have already paid, please ignore this email" | Asked for by the owner, like large companies do |
| Default templates | A patch creates `Invoice - Pay Online`, `Sales Order - Pay Online` and `Payment Received - Thank You` only when missing | Safe to run twice, and never overwrites a template staff edited. Not fixtures, because fixtures would overwrite edits on migrate |

## Data

New fields on **Paystack Gateway Setting**, section "Customer emails":

| Field | Type | Phase |
| :--- | :--- | :--- |
| `sales_invoice_email_template` | Link Email Template | 1 |
| `sales_order_email_template` | Link Email Template | 2 |
| `payment_received_email_template` | Link Email Template | 3 |
| `payment_received_modes` | Small Text | 3 |

No new doctype. No custom field on a standard doctype.

Template variables:

| Email | Top level | Extras |
| :--- | :--- | :--- |
| Sales Invoice | Every Sales Invoice field (`name`, `customer_name`, `posting_date`, `due_date`, `grand_total`, `outstanding_amount`, `currency`, `items`) | `doc`, `payment_url`, `amount` (formatted amount due), `payment_request` |
| Sales Order | Every Sales Order field (`name`, `customer_name`, `transaction_date`, `delivery_date`, `grand_total`, `currency`, `items`) | `doc`, `payment_url`, `amount`, `payment_request` |
| Payment Received | Every Payment Entry field (`name`, `party_name`, `paid_amount`, `posting_date`, `mode_of_payment`, `reference_no`, `references`) | `doc`, `amount` (formatted amount paid) |

## Phases

### Phase 1: Sales Invoice email

Build: the setting field, `utils/customer_emails.py` (render a template for a document, send it with the PDF), the Sales Invoice `on_submit` hook that enqueues it, the skip rules, the default `Invoice - Pay Online` template patch, README section "Customer emails" with the variable table.

Check automatically: unit tests for the context (top-level fields, `payment_url`), each skip rule, no second Payment Request on a resend, an empty setting sends nothing.

Check by hand: on `evergro.local` set the template, submit an invoice for a customer with an email, open the Email Queue: subject and body rendered, PDF attached, the button opens the Paystack checkout.

### Phase 2: Sales Order email

Build: `sales_order_email_template`, the Sales Order `on_submit` hook through the same code, the default `Sales Order - Pay Online` template.

Check automatically: tests for the Sales Order context and skip rules. Check by hand: submit a Sales Order on `evergro.local` and read the Email Queue.

### Phase 3: Payment received email

Build: `payment_received_email_template`, `payment_received_modes`, the Payment Entry `on_submit` hook (Receive, party type Customer, mode in the list), the default template.

Check automatically: tests for each mode, a mode not in the list, a Paystack payment booked by the webhook. Check by hand: book an EFT Payment Entry and a Paystack test payment on `evergro.local`, read the Email Queue.

### Phase 4: Production

Ask first. Update the three production templates (remove bank details, add the "already paid" line), set the fields on the live gateway setting, deploy, submit one real invoice to a staff address.

## Tests

`frappe_paystack/tests/test_customer_emails.py`, run with `bench --site evergro.local run-tests --app frappe_paystack --module frappe_paystack.tests.test_customer_emails`.

## Out of scope

- A "Resend" button on the invoice. The standard Desk email dialog can still send a template by hand.
- Overdue reminders (the `Payment Reminder - Overdue` template).
- Removing bank details from print formats.

## Open questions

None.

## Progress

- 2026-11-30: Spec written.
- 2026-11-30: Phase 1 done. `utils/customer_emails.py`, the `sales_invoice_email_template` field, the `Invoice - Pay Online` template (`templates/emails/invoice_pay_online.html`, created by `setup.ensure_email_templates()` on install and by patch `create_email_templates`), README "Customer emails". 14 tests in `test_customer_emails.py` pass, as do `test_events`, `test_payment_gateway` and `test_payment_entry`. Changes from the plan: the template is read straight from the enabled gateway row, because `resolve_paystack_settings()` returns a fixed dict that carries the secret keys; the email goes through `frappe.core.doctype.communication.email.make` so it shows on the invoice timeline like a Desk email; the job runs as the user who submitted (accounts staff, or Administrator for scheduler-made subscription invoices). By hand on `evergro.local`: submitting an invoice made one Payment Request and a Communication with the rendered subject, R 650.00, the Paystack checkout link and the "already paid" line. The send then failed because the dev site has no default outgoing email account, and that failure was logged on the invoice as designed. Known issues on the dev site, which fail the same way on `version-15`: the full suite stops in ERPNext's test records (`Debtors - _TC` is NGN), `test_subscription` needs `custom_visits_per_month` on the test plan, and `test_setup` needs the POS field `request_for_payment`.
- 2026-11-30: Phase 2 done. `sales_order_email_template`, the Sales Order `on_submit` hook through `queue_payment_request_email`, the `Sales Order - Pay Online` template (`templates/emails/sales_order_pay_online.html`), README "Sales Order email". 8 new tests (22 in `test_customer_emails.py`) pass, as do `test_events` and `test_payment_entry`. Changes from the plan: the amount due comes from the existing `api.get_payable_amount()` for both doctypes (outstanding on an invoice, total less advance paid on an order) instead of a new helper; the saved-card skip now checks the doctype, so the owner's "a Sales Order emails every customer" rule is explicit, not a side effect of Sales Order having no `subscription` field; the patch line `create_email_templates` carries a dated comment so sites that ran it in Phase 1 run it again and get the new template. The order template drops the invoice's due date and late-fee terms, because an order has no due date; it keeps the 48-hour reschedule notice. By hand on `evergro.local`: submitting `SAL-ORD-2026-00007` (R 450) made one Payment Request and a Communication with the rendered subject, order and service dates, R 450.00, the "already paid" line and a checkout link that opens for R 450.00; a resend reused the request. The send failed on the missing outgoing email account, logged on the order as in Phase 1. `ruff check` passes on the changed files; `hooks.py` and `setup.py` still have older ruff findings on lines this phase did not touch.
- 2026-11-30: Templates brought to the Evergro email standard, asked for by the owner. The standard is production's "Auto Send Quotation to Contact" notification: items table with header and total rows, "PDF attached" note, closing line, "Warm regards" signature and the full footer with address and social links. `Sales Order - Pay Online` takes its wording from production's "Confirm Schedule" template (title "Confirm Your Service", button "CONFIRM SCHEDULE & PAY") and treats the delivery date as the payment due date, as the owner decided. `Invoice - Pay Online` takes the production "Invoice - To Client" wording and terms. The footer year is rendered, not typed. Both default template tests check the sign-off; 22 tests pass. Production has no Sales Order notification and its Sales Order print format is `Sales Order PD v2` while the doctype has no default print format, so the PDF uses "Standard" until a default is set (Phase 4).
