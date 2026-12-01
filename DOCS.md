# Maintain the docs

This file tells you how to write the docs for this app. Agents: read it before you change `README.md` or add a page. Follow the habits of the Frappe Framework and ERPNext docs, not their words: never copy text from them.

## Where the docs are

| File | Kind | What goes in it |
| :--- | :--- | :--- |
| `README.md` | Reference | Install, configure, every way to take payment, what happens after, refunds, payouts, reports, security, development, troubleshooting. It came from upstream. It links to the guides |
| `ARCHITECTURE.md` | Concept | How the app is built, for a developer |
| `specs/` | Plans | One feature each. Not user docs |
| `frappe_paystack/change_log/` | Reference | One line per change a user sees |
| `docs/` | Guides | `docs/index.md` lists them. `docs/guides/` has one task each: what it is for, where to find it in Desk, the steps, what the customer sees, what can go wrong. When a `README.md` section outgrows a screen, move it to `docs/<folder>/<page>.md` with the folders below and link it from `README.md` |

`docs/` uses the same folders as our other apps: `docs/introduction/` (concepts), `docs/guides/` (one task each), `docs/development/`, `docs/reference/` (API, doctypes, settings) and `docs/images/<folder>/`.

## Who reads the docs

Two readers. Evergro staff who take payments, refund and check the books. A new developer who can code but does not know Frappe, ERPNext's payment flow or Paystack.

## Write a section

- Write in simple English. Short sentences. One instruction for each step.
- Use the names the UI shows, in bold: **Charge saved card**, **Paystack Gateway Setting**.
- Start a section with one or two sentences on what the thing is and why it matters.
- Put the usual case first and the edge cases after it.
- Say what the reader sees when a step works, and the message they get when it fails. Say the reason for a rule.
- Fields and settings are a table: field, notes.
- A side note that saves the reader from a mistake is a quote block that starts with **Note:** or **Warning:**.
- A code block is preceded by a sentence that says where it goes or where to run it.
- Keep each paragraph on one line. Do not hard-wrap. Upstream text is hard-wrapped; unwrap a paragraph when you change it.
- Keep it general. Do not write Evergro's company name, phone numbers or customers into the README, except where the README describes data the app creates for Evergro (for example the receipt Notification).
- Mark anything that does not exist yet as **Planned** with the spec number, or leave it out.
- Check every statement against the running app on `evergro.local`. If the app changed, change the README in the same commit.

## Screenshots

- The older screenshots live in `img/`. New ones go in `docs/images/guides/` as `<screen>-light.webp` and `<screen>-dark.webp`, taken with the `agent-browser` skill at 1280 px wide. The checkout page is also taken at 390 px.
- Use demo data and Test Mode. Never show a real customer, a live key, a full card number or an authorization code.
- Embed with `<picture>` and real `alt` text that says what the image shows.
- Open each image before you commit.

## Before you commit

- The README matches the running app, and planned things are marked.
- No secret, key or customer detail is in the text or an image.
- The commit message uses `docs(<area>): summary`, or the docs change goes in the same `feat`/`fix` commit as the behaviour.
