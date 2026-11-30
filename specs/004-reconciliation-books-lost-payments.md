# 004 The nightly reconciliation books a payment whose webhook was lost

Status: Draft

## Problem

Production on 2026-11-30 showed three faults in how this app notices Paystack payments.

1. **A captured payment can stay unbooked.** Customer ML5312VS paid R1,400 by card at 12:23 on 2026-11-30 (log `ilk327c5a3`, attempt reference `ilk327c5a3-2`, Paystack status `success`). Paystack's seven `charge.success` webhooks between 12:23 and 12:38 were refused with `IP 172.19.0.1 not in allowlist`, because that IP was only added to **Allowed Webhook IPs** at 13:11. Invoice IN261135 still shows R1,400 unpaid. Nothing books such a payment except the customer opening the pay link again (`utils/attempts.py` `start_attempt` settles a paid attempt). The nightly reconciliation (`ReconciliationEngine.reconcile_payment`) sees the captured payment and only writes a `Mismatch` ("Paystack captured this payment but the log is still 'Pending'").
2. **Every unpaid link raises an error each night.** `reconciliation.py` treats only HTTP **404** as "no such transaction" (`TRANSACTION_NOT_FOUND = 404`). Paystack's verify endpoint answers **400** "Transaction reference not found" for a reference nobody paid. So `get_transaction` raises, the Error Log gets "Paystack reconciliation lookup failed: <log>" and a `Failed` Integration Request is filed. Seen for `3et34q1hgo` on 26 and 27 Nov, and for `puom0ck31g`, `pgn8c14gr1`, `695j654i68`, `45f2b6idll` and `ilk327c5a3` earlier. `utils/attempts.py` already has `is_unknown_reference()`, which handles the 400 correctly.
3. **A checkout page opened without a reference says the server is down.** On 2026-11-30 at 12:00:59 `validate_payment_link` was called without `docname` (Error Log: `missing 1 required positional argument: 'docname'`). `paystack_checkout.js` `fetchStatus()` sends `docname: this.doc.reference`; when `reference` is empty, `frappe.call` drops the argument, the server raises a TypeError, and the customer reads "We could not reach the server". Seen once.

## Goal

A payment Paystack captured is booked by the next nightly run at the latest, whether or not its webhook arrived. A link nobody paid is not an error. A broken checkout link tells the customer the link is not valid.

## Decisions

| Decision | Choice | Why |
| :--- | :--- | :--- |
| How a lost payment is booked | The reconciliation calls `utils/attempts.py` `settle_paid_attempt(log, transaction)` when Paystack says `success` and the log is still `Pending` with no `payment_entry` | One owner: the same code the webhook and the reopened link use. It goes through `process_charge_webhook_event`, which is idempotent on the transaction |
| When | The existing daily reconciliation job | No new scheduler entry. A payment that waits until the night is better than one never booked; the webhook stays the fast path |
| What the run writes for a booked payment | `Reconciled`, with a note that the reconciliation booked it | Staff can see which payments arrived without a webhook |
| Unknown reference | Use `is_unknown_reference(response)` in `get_transaction` instead of the 404 check; return `None` | One rule for "Paystack never saw it", already tested in `attempts.py` |
| Integration Request for an unknown reference | Filed as `Completed` with the response, not `Failed` | A link nobody paid is a normal answer. `Failed` stays for real errors (timeout, 5xx, bad key) |
| Missing reference on the checkout page | `validate_payment_link(docname: str \| None = None)` returns `{}` for an empty name, and the page says "This payment link is not valid." when the answer is empty | Fail near the cause with a message the customer can act on |
| Allowed Webhook IPs | Not changed by this spec | See Out of scope: the real fix is the proxy setting |

## Data

No new field or doctype. Reads `Paystack Payment Log` (`status`, `payment_entry`, `payment_reference`, `transaction_id`). Writes what `process_charge_webhook_event` writes today (Payment Entry, log status, Payment Request status).

## Phases

### Phase 1: unknown references are not errors

Build: `get_transaction` uses `is_unknown_reference`. Remove `TRANSACTION_NOT_FOUND`.

Check automatically: in `tests/test_reconciliation.py`, a mocked 400 "Transaction reference not found" returns `None`, writes a `Pending` reconciliation row, files no Error Log and a `Completed` Integration Request. A mocked 500 still raises and files an Error Log.

Check by hand: on `evergro.local`, make a payment link, do not pay it, run `frappe_paystack.utils.scheduled_jobs.run_daily_reconciliation`. No Error Log appears.

### Phase 2: the reconciliation books a captured payment

Build: in `reconcile_payment`, when Paystack's status is `success` and the log is `Pending` with no `payment_entry`, call `settle_paid_attempt`, then compare again.

Check automatically: a `Pending` log with a mocked `success` transaction ends `Completed` with one Payment Entry and the invoice paid. A second run makes no second Payment Entry. A log that already has a `payment_entry` is not booked again. An `abandoned` transaction books nothing.

Check by hand: on `evergro.local`, pay a link in Paystack test mode (the webhook cannot reach the dev site), then run the daily reconciliation: the invoice is paid and the reconciliation row says it booked it.

### Phase 3: checkout without a reference

Build: the optional `docname` and the "not valid" message.

Check automatically: `validate_payment_link()` with no argument returns `{}`. A Vitest case in `js-tests/` for `fetchStatus` with an empty reference shows the message.

Check by hand: open `/paystack-checkout/` with no name and read the message.

### Phase 4: production

Ask first. Deploy, then read the next morning's reconciliation rows and Error Log.

## Tests

`frappe_paystack/tests/test_reconciliation.py` and `js-tests/`, run with `bench --site evergro.local run-tests --app frappe_paystack --module frappe_paystack.tests.test_reconciliation` and `npm test`.

## Out of scope

- **Why webhooks come from `172.19.0.1`.** The host nginx proxies to `127.0.0.1:8081`. Inside Docker the request arrives from the `frappe_v15_network` gateway `172.19.0.1`, but the container's nginx trusts `X-Forwarded-For` only from `UPSTREAM_REAL_IP_ADDRESS: 127.0.0.1` (`docker-compose.yml`). So Frappe sees `172.19.0.1` for every request, and with that IP in **Allowed Webhook IPs** the allowlist lets every sender through. The signature check still protects the webhook. The fix is server configuration (set `UPSTREAM_REAL_IP_ADDRESS` to `172.19.0.1`, restart, then remove `172.19.0.1` from **Allowed Webhook IPs**). It is in the operations roadmap, workstream 4.
- Removing old unpaid links. That is spec 002.
- Booking the R1,400 from 2026-11-30 (IN261135). That is a one-off office task, done once the owner approves it.

## Open questions

1. On 2026-10-31 Paystack sent ten `charge.success` webhooks for reference `a7rl1c0vrj` (R25) that were refused with "Invalid Paystack signature". The log no longer exists and no Payment Entry carries that reference. Was this a test from another site or key? The owner checks the Paystack dashboard. If it was real money, it is booked by hand.

## Progress

- 2026-11-30: Spec written from the production check. Nothing built.
