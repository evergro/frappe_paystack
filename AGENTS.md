# Frappe Paystack

Card payments for Evergro Landscapers on ERPNext. Read the global rules first (`~/.claude/CLAUDE.md`). This file only says what is specific to this app. Details live in `specs/`. How the app is built is in `ARCHITECTURE.md`. How to write the docs is in `DOCS.md`. What a user sees is in `README.md`.

## Goal

Every rand a customer pays through Paystack is booked once, against the right invoice, with no one at the office touching it. Customers pay by link, by saved card or automatically on their due date, and get a request and a receipt by email.

Everything in `specs/` serves that goal.

## What it is

Our fork of `mymi14s/frappe_paystack`, a Paystack gateway for ERPNext through the `payments` app. It is a general app (multi company, NGN, USD, GHS, ZAR, KES), and Evergro runs it with one company in ZAR. Keep it general: Evergro facts (phone numbers, review links, wording) live in data on the site, not in code.

| Where | Who | What the app adds |
| :--- | :--- | :--- |
| `/app` (Desk) | Staff | **Paystack** buttons on Sales Invoice, Sales Order and Dunning, Paystack Gateway Setting, the logs, five reports, the **Paystack Dashboard** workspace, the **Paystack Reconciliation** page |
| `/paystack-checkout/<log>` | Customers, guests with the link | The checkout page. `?embed=1` is the version the portal shows in an iframe |
| `/my-payments` | Customers | Their payments, receipts and refunds |
| Webhook | Paystack | `frappe_paystack.api.paystack_webhook` books a payment, refund or payout |
| Scheduler | System | Retries unbooked payments and payouts, reconciles daily, charges subscription invoices to saved cards |

## Where things are

| Thing | Value |
| :--- | :--- |
| Bench | `~/frappe-bench` (plain bench, no Docker in dev) |
| Dev site | `evergro.local` (v15), Paystack in **Test Mode** |
| Repo | GitHub `evergro/frappe_paystack`. Upstream is `mymi14s/frappe_paystack` |
| Production branch | `version-15`. There is no `main`. Production builds from `version-15` |
| Frappe app / module | `frappe_paystack` / `Frappe Paystack` |
| Code | `frappe_paystack/api.py` (webhook, links, charges), `frappe_paystack/utils/` (one module per job), doctypes under `frappe_paystack/frappe_paystack/doctype/` |
| Specs | `specs/NNN-name.md`. Each spec's **Data** section lists any field it adds |
| Docs | `README.md` is the short overview; reference is in `docs/reference/`. `DOCS.md` says how to write it |

## Rules for this app

- The site is `evergro.local`. Run every bench command with `--site evergro.local`.
- Work through a spec's phases back to back: finish a phase, run its checks, commit, then start the next. Stop only when a phase needs access, a decision or a check you cannot do yourself. This overrides the global "one phase at a time" rule for this app. Do not build anything the spec does not name.
- Branch from `version-15` (`feat/NNN-name`, `fix/...`). When the feature is done, squash merge into local `version-15` with one commit. Do not push; the owner pushes.
- Run tests only with `--app frappe_paystack`. Never run `bench run-tests` bare or with `--app erpnext` or `--app payments`: their `before_tests` hooks delete data with raw SQL.
- Lint is what CI runs, not ruff: `isort --check-only .`, `black --check .`, `flake8 .`. Line length is 110.
- Money is booked in one place. A captured charge goes through `process_charge_webhook_event` (directly, or through `utils/attempts.py` `settle_paid_attempt`), which is idempotent on the Paystack transaction id. Never write a second path that creates a Payment Entry for a charge.
- Never charge twice. Before any charge, check for an open or settled collection on the document (`has_open_collection`, `PaymentInProgress`). A saved card is charged only through `charge_saved_card`, which commits the claim first (`utils/card_charge.py`).
- The card `authorization_code` is a Password field. Never return it, log it, put it in an Integration Request or read it with `get_all`. Read it with `get_password` on the server.
- Every outbound Paystack call is logged as an Integration Request (`log_integration_request` in `utils/utils.py`), with the authorization code redacted (`redact_authorization`). Reuse the existing call helpers before you write a new one.
- Webhooks never reach `evergro.local`. To book a test payment, ask Paystack: `ReconciliationEngine("Evergro").verify_reference(ref)` then `process_charge_webhook_event({"data": tx}, "Evergro")`. Paystack answers 400 "Transaction reference not found" for an unknown reference.
- Never put live keys on a dev site. Never change payment settings, accounts or keys on production without asking the owner.
- Patches go in `patches.txt` and are safe to run twice. Fixtures and setup code live in the app (`setup.py`), never set by hand on a site.
- Change `README.md` in the same commit as the behaviour it describes. Add a line to `frappe_paystack/change_log/` for a change a user sees.
- Run `python3 scripts/generate_tree.py --write` after you add or remove files, so the tree in `ARCHITECTURE.md` stays current.
- Ask when a spec is unclear. Do not guess.

## Related apps

- `erpnext`: owns **Sales Invoice**, **Sales Order**, **Payment Request**, **Payment Entry**, **Subscription**, **Dunning**. Required.
- `payments`: owns **Payment Gateway** and **Payment Gateway Account**. Required.
- `portal`: Evergro's customer app. Calls `make_payment_link_for_owner` and `make_card_check_link`, embeds `/paystack-checkout/<log>?embed=1`, and lists saved cards. A change to those functions or to the embed messages must keep the portal working (check portal spec 009).
- `webshop`: optional. The cart's **Pay** button routes through Paystack.

## Commands

| Task | Command |
| :--- | :--- |
| Backend tests | `bench --site evergro.local run-tests --app frappe_paystack` (one module: add `--module frappe_paystack.tests.test_subscription`) |
| Frontend unit tests | `npm test` in the app folder (Vitest over `js-tests/`) |
| Browser tests | `npx cypress run` in the app folder, against `http://localhost:8000` |
| Lint | `isort --check-only . && black --check . && flake8 .` |
| Build the desk bundles | `bench build --app frappe_paystack` |
| After a hook or doctype change | `bench --site evergro.local migrate && bench --site evergro.local clear-cache` |
| CI on your machine | `docker compose -f docker/docker-compose.yml run --rm quality` (see `docker/README.md`) |
