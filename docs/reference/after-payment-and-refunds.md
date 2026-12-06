---
title: After payment, refunds and payouts
---
## After payment

### Webhook handling

`frappe_paystack.api.paystack_webhook` accepts guest requests.

| Control | Behaviour |
|---|---|
| Signature | HMAC-SHA512 over the raw body, compared in constant time. The signature selects which company's gateway the event belongs to. An event no enabled gateway's secret verifies is rejected before any handler runs. |
| Source IP | Checked against **Allowed Webhook IPs** after the signature. |
| Per-IP rate limit | 100 requests per minute, answered with HTTP 429. |
| App-wide ceiling | 1000 requests per minute across every source. |
| Company scoping | A Payment Log, Refund Log or Settlement belonging to another company is refused. |
| Duplicate events | Deduplicated on the Paystack transaction id. |
| Audit | Every rejection files an Integration Request with url `webhook`. 10 throttled requests, or 10 rejected signatures, within a minute raises one Error Log. |
| Test-mode events | An unverified event whose payload says `domain: test` is filed as `Cancelled`, is not counted toward that alert and is not booked. |

A correctly signed event is answered **200 whatever happens next**. A settlement that fails is
recovered by the retry sweep.

### Booking the payment

On `charge.success` the Payment Log is stamped with the amount, currency, Paystack fee,
transaction id and payment date, and moves to `Processed`. Then:

- **Backed by a Payment Request** (Sales Order, Sales Invoice, Webshop cart): the app calls
  ERPNext's `PaymentRequest.set_as_paid()`, which creates and submits the Payment Entry. For a
  Shopping Cart Sales Order, the same call raises and submits the Sales Invoice and allocates
  the advance to it. The log moves to `Completed`.
- **No Payment Request** (Dunning, manual links): the app builds the Payment Entry against the
  suspense account, with the gateway's Mode of Payment, the Paystack reference as the reference
  number, and the amount allocated in the receivable's own currency.
- **POS Invoice**: the log is marked `Completed` and POS writes the ledger.

If the capture and what the Payment Request bills differ by more than 0.01, nothing is booked
and the mismatch is written to the log's **Errors** field.

![Completed payment](../../img/completed.png)

### Retry sweep

Captures stuck at `Processed` with no Payment Entry are re-driven **every ten minutes**. Each
log serves an exponential wait between attempts: 10 minutes after the first attempt, doubling
up to 8 times, capped at 24 hours.

A log moves to **`Needs Attention`** when either 12 scheduled attempts have booked nothing, or
7 days have passed since the capture. `Needs Attention` means the money was captured but
nothing booked it. It is counted by a number card, listed by **Paystack Unsettled Payments**,
and raises an Error Log naming the last recorded failure.

### Complete Payment

A Payment Log at `Processed` or `Needs Attention` with no Payment Entry shows a **Complete
Payment** button under **Actions**. It verifies the capture against Paystack first, and refuses
to book anything if Paystack reports a different amount, a different currency, a non-capture, or
no transaction. Otherwise it drives the settlement once and reports the Payment Entry back to the
form.

Only one completion of a log runs at a time. The button requires **System Manager** or
**Accounts Manager**.

The same Actions menu offers **Verify Transaction** and **Open in Paystack**.

### When a webhook never arrives

The log stays at `Pending` with no transaction id. The checkout sends the log's own name as the
Paystack reference, and reconciliation looks the payment up by it. Run **Paystack
Reconciliation** from the desk, or wait for the daily pass. If Paystack says the payment succeeded, the pass books it (Payment Entry, invoice paid) and notes that in the reconciliation row. A reference nobody paid is `Pending`, not an error.

## Refunds

Refund amounts are held in the currency Paystack **charged**.

**By hand.** Open the Paystack Payment Log and use **Actions > Refund**. The button appears on a
`Completed` or `Partially Refunded` log, and the dialog caps the amount at
`Amount Paid - Total Refunded`. Refunding requires **System Manager** or **Accounts Manager**.

**On a credit note.** Tick **Auto Refund on Credit Note**. Submitting a return Sales Invoice then
refunds the original Paystack payment for the credit note's total, capped at whatever earlier
refunds left.

Each refund creates a **Paystack Refund Log**, a draft-only record that cannot be submitted or
cancelled. On `refund.processed` the log:

1. books a reversal Payment Entry, a negative allocation against a credit note, otherwise an
   unallocated payment out of the suspense account,
2. updates the payment's **Total Refunded** and moves it to `Partially Refunded` or `Refunded`,
3. emails the customer a **Paystack Refund Receipt** PDF.

Partial refunds can be repeated up to the full captured amount. Anything beyond that is refused
on validation.

Cancelling a credit note does not reverse the Paystack refund. Cancel the reversal Payment Entry
by hand.

## Settlement and fees

Every capture books the gross into the suspense account. Paystack pays out net of its fees.

A `settlement.success` webhook records a **Paystack Settlement** carrying Paystack's gross, fees,
deductions and net, then raises one Journal Entry:

| Account | Debit | Credit |
|---|---|---|
| Settlement Bank Account | net | |
| Paystack Fee Account | fees | |
| Suspense Account | deductions | gross |

A zero fee gets no row, and so does a zero deduction. The fee is recognised at payout.

Once the entry is posted, a background job walks the payout's transactions at Paystack and stamps
each matching Payment Log with the payout that cleared it and the fee Paystack kept.

A payout is recorded but not booked when:

- the gateway has no Suspense Account, Settlement Bank Account or Paystack Fee Account set,
- Paystack paid out in a currency the company does not book in,
- the gross, fees, deductions and net do not add up within 0.01, or
- the Journal Entry itself fails.

The reason is written to the settlement's **Errors** field, and the payout is retried hourly for
30 days.

