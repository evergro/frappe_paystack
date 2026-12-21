---
title: Customer emails
---
## Customer emails

### Payment request email for invoices and orders

When a Sales Invoice or Sales Order is submitted, the app creates a Paystack **Payment Request** for the amount still unpaid, and ERPNext emails it to the customer. ERPNext attaches the invoice or order as a PDF in its default print format and logs the email on the document's timeline.

Switch each one on in the **Customer Emails** section of the company's enabled **Paystack Gateway Setting**:

- **Email a Payment Request When a Sales Invoice Is Submitted**
- **Email a Payment Request When a Sales Order Is Submitted**

The request is made in the background after the submit is saved, so a mail or gateway error never stops the document from submitting. A failure is written to the Error Log on that document. The email goes to the document's contact email, else the customer's email. A customer with neither gets a comment instead.

No payment link is made for a credit note or a document with nothing unpaid. A subscription invoice that the noon job will charge to a saved card gets the [card notice](#card-notice) instead, and a customer in a Commercial Customer Group gets the [plain invoice](#commercial-customers). A Sales Order goes to every customer with a link, saved card or not, except Commercial customers, who get nothing. If an open request already exists, nothing new is sent. To send again, cancel the open request and create a new one (ERPNext hides **Resend Payment Email** once a Paystack request has its link, because its status is then Initiated). If the send fails, the request is undone and the error is logged on the document, so nothing half-sent is left behind.

Another app that sends the customer its own message for one document sets `doc.flags[SKIP_EMAIL_FLAG] = True` (from `frappe_paystack.utils.customer_emails`) before it submits; that document then gets no email.

The subject is `Your invoice from <company> | <invoice>` or `Your order from <company> | <order>`.

### Card notice

A subscription invoice that a saved card with recurring consent will pay gets the same invoice email, without the Pay Now block and with no Payment Request or link. A box says that the customer's card ending in the last four digits will be charged the invoice amount on the due date at 12:00 (or at the next 12:00 when the due date has passed), and to contact the office first to use a different card or ask a question. The card's authorization code never appears. It is sent from `utils/invoice_emails.py` from `templates/emails/invoice_card_notice.html`, which extends `invoice_layout.html`, and has the PDF attached. The hour is `COLLECTION_HOUR` in `utils/subscription.py`, which `hooks.py` also uses for the schedule.

### Commercial customers

List the Customer Groups that pay by EFT in **Commercial Customer Groups** on the Paystack Gateway Setting. Customers in a listed group, or any group below it, never get a Paystack link, a Payment Request or an automatic card charge. A submitted invoice emails them the plain invoice (`templates/emails/invoice_plain.html`): the invoice details, the PDF attached and the EFT terms with the invoice number as reference. It replaces the Notification **Auto Send Invoice to Contact**, which must stay switched off or customers get two emails. A commercial Sales Order sends no payment email. The group is read from the Customer when the invoice is submitted.

The same checkbox, **Email a Payment Request When a Sales Invoice Is Submitted**, switches all three invoice emails.

### Seeing the email

The request's **Message** field shows the template with its Jinja, because ERPNext renders it only when it sends. The email as the customer gets it is the **Communication** in the invoice's or order's activity, and in **Email Queue**.

On a dev site, set `mute_emails` in the site config and add a default outgoing Email Account. Without an outgoing account the send fails and nothing appears in the activity.

### Sending one by hand

On the invoice or order, click **Create → Payment Request** and submit it. The customer gets the same email (ERPNext's subject, `Payment Request for <name>`, which you can change before submitting).

### Saving a card needs a tick

Whenever a card is kept (a subscription pay link, the portal's card check, or a new card ticked "Save my card details for future payments" on a one-off payment) the checkout shows a required box: "I authorise {company} to charge this card automatically for my subscription invoices on their due date, and for any invoice or order that becomes overdue, until I remove the card or cancel." A subscription link says its own amounts first and adds "You also agree that {company} may charge this card for any invoice or order that becomes overdue, until you remove the card or cancel." Paying with a card that is already saved shows no box. The tick stores the consent, its time and the words on the card. Every consent counts for overdue invoices and orders too, including those given before the overdue wording (owner, 2026-12-01).

### Overdue invoices and orders

With **Auto Charge Subscription Invoices** on, the 12:00 job also looks at invoices without a subscription and Sales Orders that went overdue within the look-back window (**Collection Look-back (Days)** on the Paystack Gateway Setting, default 60) (an order is overdue after its delivery date, with nothing billed). For a customer with a card they ticked the overdue wording for, the first run emails a card notice and the next day's run charges the card, oldest first. It never charges a Commercial customer, a document with a charge in progress, or the later documents of a customer whose card was declined that day.

### Payment reminders

Tick **Send Payment Reminders** on the Paystack Gateway Setting (off by default). At 12:00, after the card charges, the job raises one ERPNext **Dunning** for each unpaid invoice that is 3, 7 and 14 days past its due date, and emails it without a PDF. Each reminder is a **Notification** (**Payment Reminder 1**, **2** and **3 (Final)**, the third also for an amended invoice), so staff edit its words in Desk and an upgrade never writes over them. The notice before an overdue card charge is a Notification too (**Card Charge Notice**, one for invoices and one for orders). Switching a Notification off stops that email; a switched-off card notice also stops the charge. To send one by hand, open the Dunning or Sales Invoice, press **Email** and pick the Email Template ending in **(send by hand)**. A reminder goes at most once a day, one level at a time, for invoices within the look-back window (**Collection Look-back (Days)**, 60). The days, the **Late Fee (%)** (10) and **Pause Service After (Days Overdue)** (30) are fields in the same **Payment Reminders** section.

- **Late fee on the invoice.** An invoice nobody has paid anything on (outstanding equals the total; no advance, payment, journal, credit note or Paystack money; nothing unallocated from the customer since it) is cancelled and amended at its third reminder, with the fee as one **Late Fee** line (the standard Item of that name, made when missing) of the fee percent of the total. The amended invoice, named `<invoice>-1`, keeps the customer, posting and due dates, subscription and payment terms; its pay link is its own. The old invoice's open Payment Request and unpaid pay links are closed, and both invoices get a comment. The submit-time payment email is skipped, so the reminder is the only email, and a customer who turned reminders off gets the amendment and no email. A second run changes nothing: an invoice with a Late Fee line is never reminded again. A failure is logged against the invoice and the others carry on. Each invoice is all or nothing: nothing is committed until its reminder is done, so a refused replacement leaves the invoice submitted as it was. The replacement keeps the old due date even when the customer's payment terms would refuse it.
- **Late fee on a Dunning.** Anything else (part paid, with an advance, a credit note or Paystack money) keeps the older way: the third Dunning carries the fee, the fee percent of what is outstanding, in the Dunning's standard fee field with no interest. The email shows the fee and the total. The pay link bills the Dunning's total, and ERPNext books the fee to the Company's **Default Income Account** as a deduction on the receipt. The Sales Invoice is not changed. The payment terms in the email templates say "Accounts overdue by 14+ days incur a 10% late fee. Service pauses after 14 days overdue." Change that text too if you change a setting.
- **Card first.** A customer whose consented card will be charged (the company auto-charges, the card is usable, the customer is not Commercial) is charged, not reminded. A declined charge, or a card that is gone, starts the reminders. A payment already in progress holds them back.
- **Commercial customers.** The same Dunning and fee, but the email has no Paystack link: it asks for an EFT of the total with the invoice number as the reference.
- **Customers who turned emails off.** A customer who switched off **Payment receipts and reminders** in the portal still gets the Dunning, with the late fee on the third, but no email. A customer with no email address gets no Dunning.
- **Older links.** A new reminder deletes the unpaid pay links of the earlier reminders, so only the newest link works and the fee cannot be skipped. A link holding money is never touched.
- **Commercial fee.** The fee stays open on the Dunning when the customer pays the invoice by EFT. Staff waive it by cancelling the Dunning, or book it with a Payment Entry against the Dunning (Create > Payment Entry on the Dunning).
- **Service pause.** A customer with an unpaid invoice overdue by the pause days gets the Customer tag **Service Paused** (filter the Customer list by it) and a comment. It is removed, with a comment, when no such invoice is left. The pause does not depend on the customer's email choice. The tag is managed by the job: do not use it by hand. The crew app reads `frappe_paystack.utils.service_pause.is_service_paused(customer)`. Setting the days to 0 stops pausing and leaves existing tags as they are.

Reminders are Sales Invoices only (not Sales Orders). A failed reminder is logged as "Paystack payment reminder failed" against its invoice and leaves no Dunning behind.

### Customers who turned emails off

With the Evergro portal installed, a customer can switch off **Invoices and payments** under Account > Notifications. That stops the optional messages: the payment receipt (and, later, reminders). The invoice email (payment link or plain invoice) and the card notice are always sent, because the terms rely on the customer receiving them. Without the portal every email is sent. The receipt Notification's condition ends with `and not doc.flags.is_receipt_opted_out`; a patch adds that on migrate unless staff changed the condition.

### Changing the email

The email is one template for invoices and orders: **Payment Gateway Account → Paystack → Default Payment Request Message**. On the company's enabled **Paystack Gateway Setting**, the **Edit payment email** button opens that account, and the message is an HTML code editor with highlighting (a display change on the standard field; saving keeps the Jinja exactly as written). ERPNext copies it into each new request's **Message**, so a change applies to requests made after it. On install and migrate the app puts its default there (`frappe_paystack/templates/emails/payment_request_message.html`) only when the field is empty or still holds ERPNext's "Please click on the link below to make your payment". It never overwrites a message you wrote.

The template is Jinja and sees:

| Variable | Value |
| :--- | :--- |
| `doc` | The Sales Invoice or Sales Order. Branch with `{% if doc.doctype == "Sales Order" %}`. Use `doc.name`, `doc.customer_name`, `doc.items`, `doc.grand_total`, `doc.outstanding_amount`, `doc.delivery_date`, and `doc.get_formatted("grand_total")` |
| `payment_url` | The Paystack checkout link |
| `frappe.utils.formatdate(...)` | Formats a date |

The app sets **Ignore XSS Filter** on both message fields (Payment Gateway Account and Payment Request), because Frappe's sanitising moves Jinja tags that sit between table rows and breaks the template. Write comparisons without `<` or `>` anyway, for example `{% if doc.discount_amount %}`.

This template is not an Email Template, so it does not appear in the **Email** dialog. The dialog gives an Email Template only the document's own fields (`name`, `customer_name`, ...), never `doc`, so a template written for the dialog must not use `doc.`.

### Payment receipt

A standard **Notification** called **Payment Received - Thank You** emails the customer a receipt when a Payment Entry is submitted. The app creates it on install and migrate, **switched off**, and never changes it after that. Switch it on and edit it in **Notification → Payment Received - Thank You**.

- It fires for a received payment from a customer (`payment_type` Receive, `party_type` Customer) whose mode of payment is in the list in its **Condition**: EFT, Bank Transfer and Paystack. Change the list there.
- It goes to the payment's **Contact Email**, which ERPNext fills from the payment's contact person (taken from the invoice when you use **Create → Payment**). A received payment without one takes the Customer's **Email Id**, unless the customer turned invoice emails off; with neither there is no receipt.
- The receipt is logged in the payment's activity as an Automated Message.
- Every Paystack payment gets the mode of payment from the gateway, so the receipt covers webhook, reopened-link and reconciliation bookings alike.
- The **Leave a Google review** button links to Evergro's Google review page, written in the message like the phone number and address. Change it there if the link changes; the portal's **Rate us on Google** uses the Company's **Google review link**.
- The message is HTML Jinja with `doc` (the Payment Entry): `doc.party_name`, `doc.name`, `doc.get_formatted("paid_amount")`, `doc.mode_of_payment`, `doc.references`.

