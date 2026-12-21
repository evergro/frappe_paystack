# 011 Reminders as Notifications

Status: Built on `feat/customer-invoice-lines`. Waits for the owner's push and deploy.

## Problem

The overdue reminders and the overdue card notice were rendered and sent by code, so changing a word needed a deploy. Owner, 2026-12-21: "I want the reminders to be using notifications so it's easy to change", and an email template for staff to send by hand.

## Goal

Every message of the overdue flow is a Notification staff edit in Desk, with a matching Email Template for the document's Email dialog.

## Decisions

| Decision | Choice | Why |
| :--- | :--- | :--- |
| Trigger | Notification event **Method**, called by the reminder job and the overdue collection job | The job still decides who and when (level, look-back, open payment, the customer's invoice switch), so nothing is sent twice |
| Records | Created when missing, at install and after migrate. Never written over | An edit in Desk stays. A wording change in the app does not reach a site that has the record |
| Switch | Shipped enabled. The gateway's **Send Payment Reminders** and **Auto Charge** switches still gate the jobs | They replace emails that were already sent by code |
| Card charge | Charged only after a notice left a Communication, noted on the document | A switched-off Notification must never lead to a charge nobody was told about |
| Failed send | The Notification logs its own error and the Dunning stands | Standard Notification behaviour |
| Manual send | Plain paragraphs, no branded layout | The Email dialog's editor drops table layouts |

## Data

No new field or doctype. Notifications: Payment Reminder 1, Payment Reminder 2, Payment Reminder 3 (Final), Payment Reminder 3 (Final, Invoice Replaced), Card Charge Notice (Overdue Invoice), Card Charge Notice (Overdue Order). Email Templates: the four "(send by hand)" records.

## Phases

One: the records, the two jobs calling them, and the Jinja methods `paystack_reminder` and `paystack_card_notice`.

## Tests

`test_payment_reminders`, `test_overdue_collection`.

## Out of scope

A fallback when a Notification fails; WhatsApp reminders.

## Open questions

None.

## Progress

- 2026-12-21: Built.
