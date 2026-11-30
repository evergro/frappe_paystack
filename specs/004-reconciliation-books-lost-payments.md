# 004 The nightly reconciliation books a payment whose webhook was lost

Status: In progress (Phases 0 to 2 built)

## Problem

Production on 2026-11-30 showed five faults in how this app notices Paystack payments.

1. **A captured payment can stay unbooked.** Customer ML5312VS paid R1,400 by card at 12:23 on 2026-11-30 (log `ilk327c5a3`, attempt reference `ilk327c5a3-2`, Paystack status `success`). Paystack's seven `charge.success` webhooks between 12:23 and 12:38 were refused with `IP 172.19.0.1 not in allowlist`, because that IP was only added to **Allowed Webhook IPs** at 13:11. Invoice IN261135 stayed unpaid until it was booked by hand on 2026-11-30 (PAY261171, see Progress). Nothing books such a payment except the customer opening the pay link again (`utils/attempts.py` `start_attempt` settles a paid attempt). The nightly reconciliation (`ReconciliationEngine.reconcile_payment`) sees the captured payment and only writes a `Mismatch` ("Paystack captured this payment but the log is still 'Pending'").
2. **Every unpaid link raises an error each night.** `reconciliation.py` treats only HTTP **404** as "no such transaction" (`TRANSACTION_NOT_FOUND = 404`). Paystack's verify endpoint answers **400** "Transaction reference not found" for a reference nobody paid. So `get_transaction` raises, the Error Log gets "Paystack reconciliation lookup failed: <log>" and a `Failed` Integration Request is filed. Seen for `3et34q1hgo` on 26 and 27 Nov, and for `puom0ck31g`, `pgn8c14gr1`, `695j654i68`, `45f2b6idll` and `ilk327c5a3` earlier. `utils/attempts.py` already has `is_unknown_reference()`, which handles the 400 correctly.
3. **A checkout page opened without a reference says the server is down.** On 2026-11-30 at 12:00:59 `validate_payment_link` was called without `docname` (Error Log: `missing 1 required positional argument: 'docname'`). `paystack_checkout.js` `fetchStatus()` sends `docname: this.doc.reference`; when `reference` is empty, `frappe.call` drops the argument, the server raises a TypeError, and the customer reads "We could not reach the server". Seen once.
4. **Test-mode webhooks look like forgeries.** On 2026-10-31 Paystack sent ten `charge.success` webhooks for `a7rl1c0vrj` (R25). Each was filed as a `Failed` Integration Request "Invalid Paystack signature", and enough of them raise the "sustained signature rejections" alert (`record_signature_rejection` in `api.py`). The payload says `data.domain: "test"`: they were test payments from a site using another test key, sent to production because the Paystack account's test webhook URL pointed at production at the time (it no longer does). A real forgery and a stray test event cannot be told apart today.
5. **Paystack payments have no mode of payment.** PAY261003, PAY261004, PAY261113 and PAY261171 (booked by the webhook path) have an empty `mode_of_payment`; PAY261005 and PAY261006 have `Paystack`, set some other way. Reports by mode of payment undercount Paystack.

## Goal

A payment Paystack captured is booked by the next nightly run at the latest, whether or not its webhook arrived. A link nobody paid is not an error. A broken checkout link tells the customer the link is not valid. A test-mode event is filed as such, not as a forgery. Every Paystack payment carries the mode of payment `Paystack`. Paystack's webhooks reach Frappe with Paystack's own IP, so the allowlist means something again.

## Decisions

| Decision | Choice | Why |
| :--- | :--- | :--- |
| How a lost payment is booked | The reconciliation calls `utils/attempts.py` `settle_paid_attempt(log, transaction)` when Paystack says `success` and the log is still `Pending` with no `payment_entry` | One owner: the same code the webhook and the reopened link use. It goes through `process_charge_webhook_event`, which is idempotent on the transaction |
| When | The existing daily reconciliation job | No new scheduler entry. A payment that waits until the night is better than one never booked; the webhook stays the fast path |
| What the run writes for a booked payment | `Reconciled`, with a note that the reconciliation booked it | Staff can see which payments arrived without a webhook |
| Unknown reference | Use `is_unknown_reference(response)` in `get_transaction` instead of the 404 check; return `None` | One rule for "Paystack never saw it", already tested in `attempts.py` |
| Integration Request for an unknown reference | Filed as `Completed` with the response, not `Failed` | A link nobody paid is a normal answer. `Failed` stays for real errors (timeout, 5xx, bad key) |
| Missing reference on the checkout page | `validate_payment_link(docname: str \| None = None)` returns `{}` for an empty name, and the page says "This payment link is not valid." when the answer is empty | Fail near the cause with a message the customer can act on |
| Test-mode event with no matching gateway | When the signature matches no gateway and `data.domain` is `test`, file the Integration Request as `Cancelled` with "Test-mode event, no gateway with this test key" and do not count it toward the signature alert | Paystack sends `domain` on every event. A live-mode event with a bad signature is still a `Failed` forgery and still counts. Nothing is booked either way, because the signature is not trusted |
| Mode of payment | Every Payment Entry booked from a Paystack payment gets `mode_of_payment = Paystack` (from the gateway setting, not hard-coded). Phase 0 finds which path leaves it empty | One rule for every booking path |
| Real client IP | The production compose file sets `UPSTREAM_REAL_IP_ADDRESS: 172.19.0.1` (the `frappe_v15_network` gateway), then `172.19.0.1` is removed from **Allowed Webhook IPs** | Fixes the cause instead of allowing the proxy's IP. Done with the next production update (Phase 6) |

## Data

No new field or doctype. Reads `Paystack Payment Log` (`status`, `payment_entry`, `payment_reference`, `transaction_id`). Writes what `process_charge_webhook_event` writes today (Payment Entry, log status, Payment Request status).

## Phases

### Phase 0: check the facts

Find the code path that leaves `mode_of_payment` empty (Payment Request `mode_of_payment`, `Payment Gateway Account`, or the entry built by `process_charge_webhook_event`). Confirm on `evergro.local` that a test-mode event signed with another key carries `data.domain = "test"`. Record both in Progress.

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

### Phase 4: test-mode events and mode of payment

Build: the `domain` check in `paystack_webhook` before `record_signature_rejection`; the mode of payment on every booked entry.

Check automatically: a payload with a bad signature and `domain: test` files a `Cancelled` request and does not count toward the alert; the same with `domain: live` files `Failed` and counts. A booked webhook payment, a reopened-link payment and a reconciliation-booked payment each have `mode_of_payment = Paystack`.

Check by hand: send a test-mode payload signed with a made-up key to `evergro.local` and read the Integration Request.

### Phase 5: production code

Ask first. Deploy, then read the next morning's reconciliation rows and Error Log. Decide with the owner whether to set `Paystack` on the earlier entries with an empty mode (PAY261003, PAY261004, PAY261113, PAY261171); that rewrites submitted records, so it is a separate, approved step.

### Phase 6: real client IP on production

Done in the same maintenance window as the next production update, because it restarts the stack. Ask first.

Build, in `/srv/containers/frappe-v15/docker-compose.yml` on the `frontend` service: `UPSTREAM_REAL_IP_ADDRESS: 172.19.0.1` (check the gateway first with `sudo docker network inspect frappe_v15_network --format '{{range .IPAM.Config}}{{.Gateway}}{{end}}'`). The host nginx already sends `X-Forwarded-For` (`/home/admin/conf/web/erp.landscapers.evergro.co.za/nginx.ssl.conf_docker`). Then `sudo docker compose up -d frontend`.

Check by hand: log in and read the IP on the new `Activity Log` row: it is your own public IP, not `172.19.0.1`. Then make a R1 test-mode or live card check and read the webhook's Integration Request: it is `Completed` and Frappe saw a Paystack IP (`52.31.139.75`, `52.49.173.169` or `52.214.14.220`). Only then remove `172.19.0.1` from **Allowed Webhook IPs** on "Live ( Automatic Collection )" and send one more webhook to check it still passes. If a webhook is refused, add `172.19.0.1` back at once: the nightly reconciliation (Phase 2) books anything missed.

Record the change in `~/.claude/CLAUDE.md` under Production server, so a rebuilt compose file keeps it.

## Tests

`frappe_paystack/tests/test_reconciliation.py` and `js-tests/`, run with `bench --site evergro.local run-tests --app frappe_paystack --module frappe_paystack.tests.test_reconciliation` and `npm test`.

## Out of scope

- Removing old unpaid links. That is spec 002.

## Open questions

None open.

Answered 2026-11-30: the Paystack account's test webhook URL has not pointed at production for a while (owner). The 31 Oct events came from before that. Phase 4 still files any stray test event as such.

Answered 2026-11-30: `a7rl1c0vrj` (31 Oct, R25) was a test payment (owner; the payload says `domain: test`). Nothing to book.

## Progress

- 2026-11-30: Spec written from the production check. Nothing built.
- 2026-11-30: With the owner's approval, the R1,400 from ML5312VS was booked on production with `settle_paid_attempt` after Paystack confirmed `ilk327c5a3-2` as `success`: PAY261171 to `1210 - Paystack - EverLands`, IN261135 Paid, ACC-PRQ-2026-00036 Paid. Checked: with `172.19.0.1` in **Allowed Webhook IPs**, `is_ip_allowed` passes `172.19.0.1` and refuses any other IP, so webhooks get through until Phase 6. Added the test-mode, mode-of-payment and real-IP parts (faults 4 and 5, Phases 0, 4 and 6) after the owner's answers.
- 2026-11-30 (lane A): Phase 0. Mode of payment: ERPNext's `PaymentRequest.create_payment_entry` copies `self.mode_of_payment` onto the entry, and `build_payment_request` never set it, so every webhook, reopened-link and reconciliation booking (all go through the Payment Request) left it empty. Fixed in `utils/payment_request.py` `ensure_request_mode` (reads the enabled gateway setting for the request's company), called when the request is built and again just before it settles, so requests already open get it too. The log path (`create_payment_entry_from_log`) and card checks already set it. The `data.domain = "test"` check is from the production payload recorded in the Problem; not re-confirmed on dev.
- 2026-11-30 (lane A): Phase 1 done (`get_transaction` uses `is_unknown_reference`, unknown reference is a `Completed` Integration Request and no Error Log; a 500 still errors). Phase 2 done: `reconcile_payment` books a `Pending` log with no entry when Paystack says `success`, with a note in the reconciliation row's `notes`. Change from plan: it also calls `create_payment_entry_from_log` straight away, because `settle_paid_attempt` only enqueues the entry job (after commit), so the log was still `Processed` and compared as a Mismatch that night.
- Not yet checked by hand: Phase 1 and 2 hand checks on `evergro.local` (no unpaid-link run, no paid test link).

**Handoff (lane A):** branch `feat/004-reconciliation-books-lost-payments` from `version-15` (which has the squash `dff3758`, the settlement fix). Phases 0 to 2 and the mode-of-payment half of Phase 4 are committed. Next: Phase 3 (optional `docname` in `validate_payment_link`, "This payment link is not valid." in `paystack_checkout.js` `fetchStatus`, Vitest case in `js-tests/`), then Phase 4 rest (`paystack_webhook` `domain` check before `record_signature_rejection`: bad signature plus `data.domain == "test"` files a `Cancelled` Integration Request and is not counted; live stays `Failed` and counts; tests), then the hand checks, README/change_log line, `python3 scripts/generate_tree.py --write`, squash merge into `version-15`. Phase 5 is production (report), Phase 6 compose change: `UPSTREAM_REAL_IP_ADDRESS: 172.19.0.1` on the `frontend` service of `/srv/containers/frappe-v15/docker-compose.yml`, then `sudo docker compose up -d frontend` (steps in the Phase 6 text above). Then specs 002 and 003 (owner answered 1.6: spec 003 lives in frappe_paystack; record it in its Open questions). Gotchas: run tests only on `test-paystack.local`, module by module; `test_payment_entry` and `test_reconciliation` pass (41 and 72 tests). Lint: `uvx isort/black/flake8` report many old findings in `api.py` and `utils/`; only check that your own lines are clean. A stash from `feat/001-customer-emails` sits in `git stash list`: not mine, leave it. A test for the settlement fix already exists and fails without it: `test_payment_entry.TestWebhookSettlement.test_a_settlement_that_stopped_part_way_still_links_what_it_booked` (confirmed failing on the old code).

