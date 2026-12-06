---
title: Security and troubleshooting
---
## Security

- **No card numbers.** Only Paystack authorization codes are stored, in an encrypted `Password`
  field. They are redacted out of every Integration Request and stored API response.
- **Per-company routing.** Each company has its own gateway, keys and suspense account. If one
  signing secret verifies for two companies, the event is dropped and an Error Log raised.
- **Roles that move money.** Refunding, charging a saved card and **Complete Payment** require
  **System Manager** or **Accounts Manager**.
- **Document permissions.** Creating a payment link, fetching a QR code and reading a customer's
  email each check the caller's read permission on the underlying document or Customer.
- **Rate limits.** The hosted checkout endpoint allows 30 calls per IP per minute, and
  `run_reconciliation` 5 per minute. Webhook limits are in [Webhook handling](after-payment-and-refunds.md#webhook-handling).
- **Audit trail.** Every outbound Paystack call files an Integration Request under the service
  name `Paystack`.

## Troubleshooting

| Symptom | Where to look |
|---|---|
| "This payment link can no longer be paid" | The log is settled, the link has passed **Payment Link Validity (Hours)**, or the document was cancelled or settled |
| Payment captured but nothing booked | The Payment Log's **Errors** field and the Error Log it names |
| Log stuck at **Needs Attention** | Fix the cause, then use **Actions > Complete Payment** |
| "No Payment Gateway Account is set up" | Save the Paystack Gateway Setting enabled, with a suspense account |
| Webhooks rejected | Integration Requests with url `webhook` carry the reason |
| Saved card declined | The Payment Log's **Errors** field names the Error Log |
| Payout recorded but no Journal Entry | The Paystack Settlement's **Errors** field says why |
| Suspense account will not clear | **Paystack Unsettled Payments** lists the captures still in it |
| Bank statement does not match Paystack | **Paystack Settlements vs Ledger**, with **Only Payouts That Do Not Tie Out** ticked |
| One secret serving two companies | An Error Log titled *one signing secret serves several companies*. Give each company its own key pair |

