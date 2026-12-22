# Architecture

How the Paystack app is built. When this file and the code disagree, the code is right: fix this file in the same commit. What a user sees is in `README.md`.

## Overview

ERPNext owns the documents and the ledger. Paystack owns the card and the money. This app sits between them: it opens a checkout for a document, charges a saved card, and when Paystack says the money is captured it books a **Payment Entry** against the document. Each attempt to collect is a **Paystack Payment Log**, and the Paystack reference of the log (or `<log>-2`, `<log>-3` for later attempts) joins the two sides.

## Boundaries

| Question | Answer |
| :--- | :--- |
| Can it be installed alone? | With `erpnext` and `payments` (`required_apps`). No Evergro app is needed |
| Frappe versions | v15 in production. CI also runs v16 |
| Touches Desk | Buttons on Sales Invoice, Sales Order, Dunning (`doctype_js`), POS (`paystack_pos.bundle.js`), the reconciliation page, the workspace |
| Touches the website | `/paystack-checkout/<log>`, `/my-payments`, the Webshop cart guard (`web_include_js`), `update_website_context` |
| Used by | `portal` (payment links, card check, saved cards, the embedded checkout) |

## How a payment flows

```text
Sales Invoice / Sales Order ──on_submit──▶ utils/customer_emails.py
   │                                       (queues the customer's email: a Payment Request, a card notice or a plain invoice, specs 001 and 006)
   ▼
Payment Request (ERPNext) ──▶ Paystack Payment Log ──▶ /paystack-checkout/<log>
   utils/payment_request.py                                │  www/paystack-checkout, utils/checkout.py
                                                           │  start_payment_attempt → reference <log>, <log>-2 …
                                                           ▼  (utils/attempts.py)
                                              Paystack popup or hosted page
                                                           │
             ┌─────────────────────────────────────────────┼──────────────────────────────┐
             ▼                                             ▼                              ▼
   webhook charge.success                    confirm_payment_attempt            daily reconciliation
   api.paystack_webhook                      (the page, after success)          utils/reconciliation.py
             └──────────────▶ api.process_charge_webhook_event ◀───────────────────────┘
                              idempotent on the transaction id
                                           │
                    ┌──────────────────────┼──────────────────────────┐
                    ▼                      ▼                          ▼
         PaymentRequest.set_as_paid   Payment Entry built here     POS Invoice: log Completed,
         (Invoice, Order, cart)       (Dunning, manual links)      POS writes the ledger
                                           │
               stuck at Processed ──▶ retry_stuck_settlements (every 10 min) ──▶ Needs Attention
```

Saved cards: a settled card charge stores a **Paystack Customer Authorization**. `charge_authorization` in `utils/utils.py` charges it with no checkout. The `utils/subscription.py` job, at 12:00 site time, does this for invoices ERPNext Subscriptions raised, when **Auto Charge Subscription Invoices** is on, and only on a card whose customer ticked the recurring consent (the card carries `recurring_consent`, copied from the log that saved it).

Payouts: `settlement.success` records a **Paystack Settlement** and one Journal Entry (bank, fee, suspense) in `utils/settlement.py`. Refunds: a **Paystack Refund Log** and a reversal Payment Entry on `refund.processed`.

## Backend

| Part | Where | What it does |
| :--- | :--- | :--- |
| Hooks | `frappe_paystack/hooks.py` | `doc_events` (Sales Invoice and Sales Order `on_submit`), `scheduler_events`, `doctype_js`, bundles, `website_route_rules`, Jinja helpers |
| API | `frappe_paystack/api.py` | The webhook and its guards (signature, IP, rate limits), `process_charge_webhook_event`, `process_refund_webhook_event`, payment links (`create_payment_link`, `make_payment_link`, `make_payment_link_for_owner`, `make_card_check_link`), saved card charges, refunds, Complete Payment. The biggest file; new work goes in `utils/` |
| Gateway and HTTP | `utils/__init__.py`, `utils/utils.py` | Settings per company, the Paystack HTTP calls with Integration Request logging, signatures, currency and minor units, `charge_authorization` |
| Card charges | `utils/card_charge.py` | The claim committed before a saved-card charge, and what became of an unanswered one (spec 014) |
| Attempts | `utils/attempts.py` | One reference per attempt, `settle_paid_attempt`, `is_unknown_reference`, `PaymentInProgress` |
| Checkout | `utils/checkout.py`, `utils/payer_details.py`, `utils/card_check.py` | What the checkout page shows, the logged-in payer's details, the card check |
| Payment Request | `utils/payment_request.py` | Links backed by ERPNext's Payment Request |
| Customer emails | `utils/customer_emails.py`, `utils/invoice_emails.py`, `utils/customer_kind.py` | Which email a submitted invoice gets (`get_email_kind`): the Payment Request link, the card notice, or the plain invoice for Commercial Customer Groups (specs 001 and 006) |
| Subscriptions | `utils/subscription.py`, `utils/authorization_consent.py` | `collectable_invoices`, `collect_subscription_payments` (daily at `COLLECTION_HOUR`, 12:00 site time), recurring consent on the saved card and its backfill |
| Payment reminders | `utils/payment_reminders.py`, `utils/service_pause.py` | A Dunning at 3, 7 and 14 days overdue with the late fee on the third, the reminder email, and the Service Paused Customer tag (spec 008). Run at the end of the noon collection |
| Reconciliation | `utils/reconciliation.py` (`ReconciliationEngine`), `utils/reconciliation_api.py`, `utils/scheduled_jobs.py` | Compares logs with Paystack, writes **Paystack Reconciliation Log** |
| Payouts | `utils/settlement.py` | Settlements, the Journal Entry, the hourly retry |
| Sweeps | `utils/sweep.py` | Shared reporting for the retry jobs |
| Portal and website | `utils/portal.py`, `www/my-payments`, `www/paystack-checkout` | `/my-payments` and website permissions |
| POS and print | `utils/pos_payment.py`, `utils/printing.py`, `utils/qr.py` | POS links, the print format helpers, QR codes |
| Dashboard | `dashboard_widgets.py`, `utils/dashboard.py`, `frappe_paystack/dashboard_chart_source/` | The management cards and charts of the **Paystack Dashboard** (spec 009): their definitions, the queries behind the Custom ones (each checks for Accounts Manager or System Manager), and where the optional Open Referrals card sits |
| Install and patches | `setup.py`, `migration.py`, `patches/v15_0/` | Gateway, Mode of Payment, workspace widgets (on install and after every migrate), the receipt Notification, the Payment Request message |

## DocTypes

### Owned by this app

| DocType | What it holds |
| :--- | :--- |
| `Paystack Gateway Setting` | One per company: keys, accounts, checkout mode, auto charge and email switches |
| `Paystack Payment Log` | One collection attempt on a document: amount, status, reference, transaction id, Payment Entry |
| `Paystack Customer Authorization` | A saved card. `authorization_code` is a Password field |
| `Paystack Refund Log` | One refund |
| `Paystack Settlement` | One payout and its Journal Entry |
| `Paystack Reconciliation Log` | One reconciliation result |

### Standard doctypes used

`Payment Gateway`, `Payment Gateway Account` (payments), `Payment Request`, `Payment Entry`, `Journal Entry`, `Sales Invoice`, `Sales Order`, `POS Invoice`, `Dunning`, `Tag` (Service Paused), `Subscription`, `Mode of Payment`, `Notification`, `Integration Request`, `Error Log`.

## Scheduled jobs

| When | Job |
| :--- | :--- |
| Every 10 minutes | `paystack_payment_log.retry_stuck_settlements` |
| Hourly (long) | `utils.settlement.retry_unposted_settlements` |
| Daily at 12:00 site time | `utils.subscription.collect_subscription_payments`, which ends by calling `utils.payment_reminders.send_payment_reminders` |
| Daily (long) | `utils.scheduled_jobs.run_daily_reconciliation`, `utils.stale_links.remove_all_unpaid_links` |

## Security

- The webhook is a guest method. It trusts nothing until a gateway's secret verifies the HMAC-SHA512 signature, then checks the IP list and rate limits.
- Charging a saved card, refunding and **Complete Payment** need **System Manager** or **Accounts Manager**.
- Links, QR codes and customer emails check read permission on the document or Customer. `make_payment_link_for_owner` runs as Administrator and trusts its caller (the portal) to have checked ownership.
- Authorization codes are encrypted and redacted from every Integration Request.

## File tree

Generated by `python3 scripts/generate_tree.py --write`. Do not edit by hand.

<!-- tree:start -->
```text
frappe_paystack/
├── .github/
│   ├── scripts/
│   │   └── run-tests-with-coverage.sh
│   └── workflows/
│       └── ci.yml
├── cypress/
│   ├── fixtures/
│   │   ├── charge_success.json
│   │   ├── settlement_success.json
│   │   └── shop.json
│   ├── integration/
│   │   ├── customer_portal.js
│   │   ├── paystack_settlement.js
│   │   ├── pos_payment_link.js
│   │   ├── pos_payment_settlement.js
│   │   └── webshop_checkout.js
│   └── support/
│       ├── commands.js
│       └── e2e.js
├── docker/
│   ├── docker-compose.yml
│   ├── Dockerfile
│   ├── lib-checkout.sh
│   ├── README.md
│   ├── run-quality-job.sh
│   ├── run-security-job.sh
│   └── run-server-job.sh
├── docs/
│   ├── development/
│   │   └── testing.md
│   ├── guides/
│   │   ├── auto-charge-on-the-due-date.md
│   │   ├── clean-up-unpaid-payment-links.md
│   │   ├── customer-emails-and-the-payment-message.md
│   │   ├── find-lost-payments-with-reconciliation.md
│   │   ├── pay-from-the-portal.md
│   │   ├── payment-reminders-and-service-pause.md
│   │   ├── read-the-paystack-dashboard.md
│   │   ├── saved-cards-and-recurring-consent.md
│   │   ├── subscription-status-after-payment.md
│   │   └── take-a-payment.md
│   ├── images/
│   │   └── guides/
│   │       ├── checkout-consent-light.webp
│   │       ├── checkout-link-stopped-light.webp
│   │       ├── checkout-page-light.webp
│   │       ├── checkout-page-mobile-light.webp
│   │       ├── checkout-saved-card-light.webp
│   │       ├── customer-service-paused-dark.webp
│   │       ├── customer-service-paused-light.webp
│   │       ├── dialog-charge-saved-card-dark.webp
│   │       ├── dialog-charge-saved-card-light.webp
│   │       ├── dialog-partial-payment-dark.webp
│   │       ├── dialog-partial-payment-light.webp
│   │       ├── dialog-pay-now-dark.webp
│   │       ├── dialog-pay-now-light.webp
│   │       ├── dunning-form-dark.webp
│   │       ├── dunning-form-light.webp
│   │       ├── dunning-list-dark.webp
│   │       ├── dunning-list-light.webp
│   │       ├── email-card-notice-light.webp
│   │       ├── email-payment-link-light.webp
│   │       ├── email-receipt-light.webp
│   │       ├── email-reminder-light.webp
│   │       ├── gateway-auto-charge-dark.webp
│   │       ├── gateway-auto-charge-light.webp
│   │       ├── gateway-customer-emails-dark.webp
│   │       ├── gateway-customer-emails-light.webp
│   │       ├── gateway-payment-reminders-dark.webp
│   │       ├── gateway-payment-reminders-light.webp
│   │       ├── invoice-after-bank-transfer-dark.webp
│   │       ├── invoice-after-bank-transfer-light.webp
│   │       ├── invoice-before-bank-transfer-dark.webp
│   │       ├── invoice-before-bank-transfer-light.webp
│   │       ├── invoice-paystack-menu-dark.webp
│   │       ├── invoice-paystack-menu-light.webp
│   │       ├── notification-payment-received-dark.webp
│   │       ├── notification-payment-received-light.webp
│   │       ├── payment-gateway-account-dark.webp
│   │       ├── payment-gateway-account-light.webp
│   │       ├── payment-log-completed-dark.webp
│   │       ├── payment-log-completed-light.webp
│   │       ├── payment-log-list-dark.webp
│   │       ├── payment-log-list-light.webp
│   │       ├── payment-log-needs-attention-dark.webp
│   │       ├── payment-log-needs-attention-light.webp
│   │       ├── payment-request-form-dark.webp
│   │       ├── payment-request-form-light.webp
│   │       ├── paystack-dashboard-dark.webp
│   │       ├── paystack-dashboard-light.webp
│   │       ├── portal-checkout-desktop-light.webp
│   │       ├── portal-checkout-mobile-light.webp
│   │       ├── portal-payments-light.webp
│   │       ├── reconciliation-log-mismatch-dark.webp
│   │       ├── reconciliation-log-mismatch-light.webp
│   │       ├── reconciliation-page-dark.webp
│   │       ├── reconciliation-page-light.webp
│   │       ├── saved-card-form-dark.webp
│   │       ├── saved-card-form-light.webp
│   │       ├── subscription-status-comment-dark.webp
│   │       ├── subscription-status-comment-light.webp
│   │       ├── subscription-unpaid-dark.webp
│   │       └── subscription-unpaid-light.webp
│   ├── reference/
│   │   ├── after-payment-and-refunds.md
│   │   ├── customer-emails.md
│   │   ├── reports-and-monitoring.md
│   │   ├── security-and-troubleshooting.md
│   │   ├── settings-and-webhook.md
│   │   └── taking-payment.md
│   └── index.md
├── frappe_paystack/
│   ├── change_log/
│   │   └── v15/
│   │       ├── v15_10_0.md
│   │       ├── v15_10_1.md
│   │       ├── v15_11_0.md
│   │       ├── v15_12_0.md
│   │       ├── v15_13_0.md
│   │       ├── v15_5_0.md
│   │       ├── v15_6_0.md
│   │       ├── v15_7_0.md
│   │       ├── v15_8_0.md
│   │       └── v15_9_0.md
│   ├── config/
│   │   ├── __init__.py
│   │   └── desktop.py
│   ├── frappe_paystack/
│   │   ├── dashboard_chart_source/
│   │   │   ├── customers_on_auto_charge/
│   │   │   ├── open_dunnings_by_level/
│   │   │   ├── overdue_by_age/
│   │   │   ├── payment_links_sent_vs_paid/
│   │   │   ├── paystack_collected_by_method/
│   │   │   └── __init__.py
│   │   ├── doctype/
│   │   │   ├── paystack_customer_authorization/
│   │   │   ├── paystack_customer_group/
│   │   │   ├── paystack_gateway_setting/
│   │   │   ├── paystack_payment_log/
│   │   │   ├── paystack_reconciliation_log/
│   │   │   ├── paystack_refund_log/
│   │   │   ├── paystack_settlement/
│   │   │   └── __init__.py
│   │   ├── page/
│   │   │   ├── paystack_reconciliation/
│   │   │   └── __init__.py
│   │   ├── print_format/
│   │   │   ├── paystack_invoice_with_payment_link/
│   │   │   ├── paystack_payment_receipt/
│   │   │   ├── paystack_refund_receipt/
│   │   │   └── __init__.py
│   │   ├── report/
│   │   │   ├── customer_paystack_volume/
│   │   │   ├── paystack_activity/
│   │   │   ├── paystack_settlements_vs_ledger/
│   │   │   ├── paystack_transactions/
│   │   │   ├── paystack_unsettled_payments/
│   │   │   └── __init__.py
│   │   ├── workspace/
│   │   │   └── paystack_dashboard/
│   │   └── __init__.py
│   ├── patches/
│   │   ├── v15_0/
│   │   │   ├── __init__.py
│   │   │   ├── abandon_expired_settlements.py
│   │   │   ├── backfill_authorization_consent.py
│   │   │   ├── backfill_authorization_consent_from_newest_log.py
│   │   │   ├── backfill_payment_request.py
│   │   │   ├── create_dashboard_widgets.py
│   │   │   ├── create_payment_gateway.py
│   │   │   ├── create_receipt_notification.py
│   │   │   ├── drop_payment_log_raw_response.py
│   │   │   ├── drop_refund_log_submittable.py
│   │   │   ├── drop_weekly_reconciliation_report.py
│   │   │   ├── receipt_condition_without_flags.py
│   │   │   ├── receipt_obeys_notification_settings.py
│   │   │   ├── refresh_email_layout.py
│   │   │   ├── refresh_email_wording.py
│   │   │   ├── remove_emoji_from_receipt_subject.py
│   │   │   ├── rename_manual_override.py
│   │   │   ├── rename_patch_log.py
│   │   │   ├── rename_scheduled_jobs.py
│   │   │   ├── route_payments_per_company.py
│   │   │   ├── seed_payment_log_retries.py
│   │   │   ├── set_payment_request_message.py
│   │   │   ├── set_refunded_status.py
│   │   │   ├── shipped_email_versions.json
│   │   │   └── show_payment_message_in_code_editor.py
│   │   └── __init__.py
│   ├── public/
│   │   ├── css/
│   │   │   ├── paystack_checkout.css
│   │   │   ├── paystack_reconciliation.bundle.css
│   │   │   └── summer_special.css
│   │   ├── images/
│   │   │   └── summer-hero.jpg
│   │   └── js/
│   │       ├── dunning.js
│   │       ├── paystack_actions.bundle.js
│   │       ├── paystack_cart_guard.bundle.js
│   │       ├── paystack_checkout.js
│   │       ├── paystack_pos.bundle.js
│   │       ├── sales_invoice.js
│   │       ├── sales_order.js
│   │       ├── summer_special.js
│   │       ├── summer_special.js.bak
│   │       └── vue.global.js
│   ├── templates/
│   │   ├── emails/
│   │   │   ├── invoice_card_notice.html
│   │   │   ├── invoice_layout.html
│   │   │   ├── invoice_plain.html
│   │   │   ├── payment_received.html
│   │   │   ├── payment_request_message.html
│   │   │   ├── phone.html
│   │   │   ├── pos_payment_link.html
│   │   │   └── terms.html
│   │   ├── reminders/
│   │   │   ├── card_notice.html
│   │   │   ├── pay_box.html
│   │   │   ├── reminder_1.html
│   │   │   ├── reminder_2.html
│   │   │   ├── reminder_final.html
│   │   │   ├── staff_card_notice.html
│   │   │   ├── staff_reminder_1.html
│   │   │   ├── staff_reminder_2.html
│   │   │   └── staff_reminder_final.html
│   │   └── __init__.py
│   ├── tests/
│   │   ├── __init__.py
│   │   ├── factories.py
│   │   ├── session_setup.py
│   │   ├── test_activity.py
│   │   ├── test_api.py
│   │   ├── test_authorization_consent.py
│   │   ├── test_base.py
│   │   ├── test_card_charging.py
│   │   ├── test_checkout_csrf.py
│   │   ├── test_checkout_guest.py
│   │   ├── test_checkout_lines.py
│   │   ├── test_company_routing.py
│   │   ├── test_complete_payment.py
│   │   ├── test_consent_backfill.py
│   │   ├── test_consent_box.py
│   │   ├── test_correlation.py
│   │   ├── test_customer_emails.py
│   │   ├── test_dashboard.py
│   │   ├── test_dunning.py
│   │   ├── test_email_markers.py
│   │   ├── test_email_text.py
│   │   ├── test_email_widths.py
│   │   ├── test_events.py
│   │   ├── test_factories.py
│   │   ├── test_health_cards.py
│   │   ├── test_invoice_emails.py
│   │   ├── test_isolation.py
│   │   ├── test_late_fee_amendment.py
│   │   ├── test_message_policy.py
│   │   ├── test_migration.py
│   │   ├── test_multicurrency.py
│   │   ├── test_needs_attention.py
│   │   ├── test_overdue_collection.py
│   │   ├── test_payable.py
│   │   ├── test_payment_entry.py
│   │   ├── test_payment_gateway.py
│   │   ├── test_payment_log.py
│   │   ├── test_payment_reminders.py
│   │   ├── test_portal_state.py
│   │   ├── test_pos.py
│   │   ├── test_printing.py
│   │   ├── test_reconciliation.py
│   │   ├── test_recorded_email.py
│   │   ├── test_refund.py
│   │   ├── test_reports.py
│   │   ├── test_saved_cards.py
│   │   ├── test_service_pause.py
│   │   ├── test_settlement.py
│   │   ├── test_settlement_backoff.py
│   │   ├── test_setup.py
│   │   ├── test_stale_links.py
│   │   ├── test_subscription.py
│   │   ├── test_subscription_status.py
│   │   ├── test_sweep.py
│   │   ├── test_utils.py
│   │   ├── test_webhook_rate_limit.py
│   │   ├── test_www_pages.py
│   │   └── ui_test_helpers.py
│   ├── utils/
│   │   ├── __init__.py
│   │   ├── attempts.py
│   │   ├── authorization_consent.py
│   │   ├── card_charge.py
│   │   ├── card_check.py
│   │   ├── checkout.py
│   │   ├── customer_emails.py
│   │   ├── customer_kind.py
│   │   ├── dashboard.py
│   │   ├── email_text.py
│   │   ├── invoice_emails.py
│   │   ├── isolation.py
│   │   ├── late_fee_amendment.py
│   │   ├── notification_settings.py
│   │   ├── overdue_collection.py
│   │   ├── payer_details.py
│   │   ├── payment_reminders.py
│   │   ├── payment_request.py
│   │   ├── portal.py
│   │   ├── pos_payment.py
│   │   ├── printing.py
│   │   ├── qr.py
│   │   ├── reconciliation.py
│   │   ├── reconciliation_api.py
│   │   ├── recorded_email.py
│   │   ├── reminder_notices.py
│   │   ├── scheduled_jobs.py
│   │   ├── service_pause.py
│   │   ├── settlement.py
│   │   ├── stale_links.py
│   │   ├── subscription.py
│   │   ├── subscription_status.py
│   │   ├── sweep.py
│   │   └── utils.py
│   ├── www/
│   │   ├── my-payments/
│   │   │   ├── index.html
│   │   │   └── index.py
│   │   ├── paystack-checkout/
│   │   │   ├── index.html
│   │   │   └── index.py
│   │   ├── promo/
│   │   │   ├── summer-special.html
│   │   │   ├── summer-special.html.bak
│   │   │   └── summer-special.py
│   │   └── __init__.py
│   ├── __init__.py
│   ├── api.py
│   ├── dashboard_widgets.py
│   ├── events.py
│   ├── hooks.py
│   ├── migration.py
│   ├── modules.txt
│   ├── patches.txt
│   └── setup.py
├── img/
│   ├── completed.png
│   ├── gateway.png
│   ├── payment.png
│   ├── payment_button.png
│   ├── payment_page.png
│   ├── paystack-dashboard-dark.webp
│   └── paystack-dashboard-light.webp
├── js-tests/
│   ├── activity_report.test.js
│   ├── apply_payment.test.js
│   ├── cart_guard.test.js
│   ├── checkout_display.test.js
│   ├── checkout_page.test.js
│   ├── complete_payment.test.js
│   ├── form_actions.test.js
│   ├── form_scripts.test.js
│   ├── form_setup.test.js
│   ├── payment_log_headline.test.js
│   ├── reconciliation_form.test.js
│   ├── relabel_button.test.js
│   ├── request_handler.test.js
│   ├── settlements_report.test.js
│   ├── show_charge_url.test.js
│   ├── stubs.js
│   ├── tender.test.js
│   ├── unsettled_report.test.js
│   ├── watch_payment.test.js
│   ├── web_stubs.js
│   └── wiring.test.js
├── scripts/
│   └── generate_tree.py
├── specs/
│   ├── 001-customer-emails.md
│   ├── 002-remove-unpaid-payment-logs.md
│   ├── 003-subscription-status-on-payment.md
│   ├── 004-reconciliation-books-lost-payments.md
│   ├── 005-charge-on-due-date.md
│   ├── 006-consent-and-invoice-emails.md
│   ├── 007-charge-overdue-with-consent.md
│   ├── 008-payment-reminders.md
│   ├── 009-dashboard-cards.md
│   ├── 010-late-fee-amends-the-invoice.md
│   ├── 011-reminders-as-notifications.md
│   ├── 012-reminder-run-survives-a-failure.md
│   ├── 013-customer-emails-in-evergros-voice.md
│   └── 014-charge-every-due-invoice.md
├── .coveragerc
├── .dockerignore
├── .flake8
├── .gitignore
├── .pre-commit-config.yaml
├── AGENTS.md
├── ARCHITECTURE.md
├── CLAUDE.md
├── cypress.config.js
├── DOCS.md
├── LICENSE-EVERGRO.md
├── license.txt
├── package-lock.json
├── package.json
├── pyproject.toml
├── README.md
├── vitest.config.js
└── yarn.lock
```
<!-- tree:end -->
