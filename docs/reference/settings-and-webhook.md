---
title: Settings and webhook
---
## Requirements

| | |
|---|---|
| Frappe | `>= 15.0.0` |
| ERPNext | `>= 15.0.0` |
| Payments | the `payments` app |
| Python | `>= 3.10, < 3.15` |

Supported charge currencies are **NGN**, **USD**, **GHS**, **ZAR** and **KES**.

## Install

```bash
bench get-app frappe_paystack https://github.com/mymi14s/frappe_paystack
bench --site your-site install-app frappe_paystack
bench --site your-site migrate
```

Installing creates the **Paystack** Mode of Payment, registers **Paystack** as a Payment
Gateway, and builds the number cards and charts of the **Paystack Dashboard** workspace.

## Configure

Open **Paystack Gateway Setting** and create one record per company. Only one enabled
gateway per company is allowed.

![Gateway setting](../../img/gateway.png)

| Field | Notes |
|---|---|
| **Gateway Name** | Names the record. |
| **Public Key**, **Secret Key** | From the [Paystack dashboard](https://dashboard.paystack.com/#/settings/developers). Validated against **Test Mode** on save. |
| **Webhook Secret** | Optional. Leave blank to verify webhooks with the secret key. |
| **Enabled** | Registers the gateway and creates its Payment Gateway Account. |
| **Test Mode** | Declares which key pair is in use. |
| **Company** | The company this gateway collects for. |
| **Currency** | Must equal the company's default currency. |
| **Suspense Account** | Required. Every capture is booked here at the gross amount. |
| **Mode of Payment** | Required. Put on each Payment Entry the app books. |
| **Checkout Mode** | `Inline` or `Hosted`. Defaults to `Inline`. |
| **Payment Link Validity (Hours)** | How long a checkout link accepts payment. `0`, the default, never expires. |
| **Allowed Webhook IPs** | One address or CIDR range per line, or comma separated. Empty accepts any source. |
| **Auto Refund on Credit Note** | See [Refunds](after-payment-and-refunds.md#refunds). |
| **Settlement Bank Account**, **Paystack Fee Account** | See [Settlement and fees](after-payment-and-refunds.md#settlement-and-fees). |
| **Auto Charge Subscription Invoices** | See [Subscriptions](taking-payment.md#subscriptions). |
| **Commercial Customer Groups** | See [Commercial customers](customer-emails.md#commercial-customers). |

A minimal working setup:

```
Gateway Name ........ Paystack NGN
Company ............. Acme Trading Ltd
Currency ............ NGN
Public Key .......... pk_test_xxxxxxxxxxxxxxxxxxxx
Secret Key .......... sk_test_xxxxxxxxxxxxxxxxxxxx
Test Mode ........... yes
Suspense Account .... Paystack Suspense - ATL
Mode of Payment ..... Paystack
Checkout Mode ....... Inline
Enabled ............. yes
```

Add **Settlement Bank Account** and **Paystack Fee Account** to have payouts booked.

### Webhook

In the Paystack dashboard, set the webhook URL to:

```
https://your-site.com/api/method/frappe_paystack.api.paystack_webhook
```

Send at least `charge.success`, `charge.failed`, `refund.processed` and `refund.failed`.
Add `settlement.success` to have payouts booked.

Paystack's sending addresses can be pasted into **Allowed Webhook IPs**, one per line:

```
52.31.139.75
52.49.173.169
52.214.14.220
```


## What the app adds

**Doctypes**: Paystack Gateway Setting, Paystack Payment Log, Paystack Refund Log, Paystack
Reconciliation Log, Paystack Settlement, Paystack Customer Authorization.

**Print formats**: Paystack Invoice with Payment Link (Sales Invoice), Paystack Payment Receipt
(Paystack Payment Log), Paystack Refund Receipt (Paystack Refund Log).

**Web pages**: `/paystack-checkout/<reference>`, `/my-payments`.
