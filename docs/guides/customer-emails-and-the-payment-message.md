---
title: Customer emails and the payment message
---
The app sends a customer three kinds of email about an invoice, and a receipt after they pay. One setting switches the invoice emails on. One template, the **Default Payment Request Message**, holds the wording of the pay-link email. This guide says who gets which email, how to read what was sent and how to change the wording.

To find it: Desk (`/app`) > **Paystack Gateway Setting** > the **Customer Emails** section. The wording is in **Payment Gateway Account** > **Paystack**. The receipt is in **Notification** > **Payment Received - Thank You**.

## 1. Who gets which email

When a Sales Invoice is submitted, the customer gets one of three emails, all with the invoice PDF attached:

| Customer | Email | Subject |
| :--- | :--- | :--- |
| Most customers | The invoice with a **Pay now** button. A Payment Request and a pay link are made | `Your invoice from <company> \| <invoice>` |
| A subscriber whose saved card has recurring consent | The invoice with an **Automatic Card Payment** box and no link. See [Auto-charge on the due date](auto-charge-on-the-due-date.md) | Same |
| A customer in a **Commercial Customer Group** | The plain invoice with the EFT terms and the invoice number as the reference. No Paystack link | Same |

A Sales Order gets `Your order from <company> | <order>` with a link, except for Commercial customers, who get nothing. No email goes for a credit note or a document with nothing unpaid. If an open Payment Request already exists, nothing new is sent.

The email goes to the document's contact email, else the customer's email. A customer with neither gets a comment on the invoice: "No payment email sent: the customer has no email address."

## 2. Switch it on

1. Open **Paystack Gateway Setting** and select the enabled gateway.
2. In **Customer Emails**, tick **Email a Payment Request When a Sales Invoice Is Submitted**. This one box switches all three invoice emails.
3. Tick **Email a Payment Request When a Sales Order Is Submitted** if you want orders emailed too.
4. Add the Customer Groups that pay by EFT to **Commercial Customer Groups**.
5. Select **Save**.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/gateway-customer-emails-dark.webp">
  <img src="../images/guides/gateway-customer-emails-light.webp" alt="The Customer Emails section of the Paystack Gateway Setting with both Email a Payment Request boxes ticked, their help text, and an empty Commercial Customer Groups field">
</picture>

The email is made in the background after the submit is saved, so a mail or gateway error never stops the document from submitting. A failure is written to the Error Log on that document.

> **Warning:** The Notification **Auto Send Invoice to Contact** must stay switched off, or customers get two emails.

## 3. See what was sent

The Payment Request's **Message** field shows the template with its Jinja, because ERPNext only fills it in when it sends. To see the email as the customer got it, open the invoice and look at its activity. The sent email is there as a communication.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/payment-request-form-dark.webp">
  <img src="../images/guides/payment-request-form-light.webp" alt="A Payment Request in Desk with the status Initiated, the Payment Entry and Payment Order connections, the mode of payment Paystack, the customer, and the reference to the Sales Invoice it bills">
</picture>

<img src="../images/guides/email-payment-link-light.webp" alt="The pay-link email as a customer sees it: Evergro header, an invoice summary with number, date, amount due R450.00 and due date, the Services Rendered table, a yellow Secure Payment box with a PAY NOW button, a note that the PDF is attached, contact details and the payment terms">

Emails are drawn in light colours only, so there is no dark picture.

On a dev site, `mute_emails` is set and the mail is not sent. It still shows in the activity and in **Email Queue** as **Not Sent**. A default outgoing Email Account must exist, or the send fails and nothing appears.

## 4. Send one by hand

On the invoice or order choose **Create** > **Payment Request** and submit it. The customer gets the same email, with ERPNext's subject `Payment Request for <name>`, which you can change before you submit. To send the automatic email again, cancel the open Payment Request first.

## 5. Change the wording

1. Open the gateway setting and select **Edit payment email**, or go to **Payment Gateway Account** > **Paystack - ZAR - E**.
2. Edit **Default Payment Request Message**. It is HTML with Jinja.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/payment-gateway-account-dark.webp">
  <img src="../images/guides/payment-gateway-account-light.webp" alt="The Paystack Payment Gateway Account in Desk with the gateway, account, channel Email, currency ZAR and company, and the Default Payment Request Message shown as a code editor with line numbers and Jinja">
</picture>

3. Select **Save**. ERPNext copies the message into each new request, so a change applies to requests made after it, not to ones already sent.

The template can use:

| Variable | Value |
| :--- | :--- |
| `doc` | The Sales Invoice or Sales Order (`doc.name`, `doc.customer_name`, `doc.items`, `doc.grand_total`, `doc.outstanding_amount`) |
| `payment_url` | The Paystack checkout link |
| `frappe.utils.formatdate(...)` | Formats a date |

The app never overwrites a message you wrote. It only puts its default there when the field is empty. Write comparisons without `<` or `>`. The terms sentence in the template ("Accounts overdue by 14+ days may incur a 10% late fee") is plain text: change it by hand if you change the reminder settings.

> **Note:** This template is not an Email Template, so it does not appear in the **Email** dialog on a document.

## 6. The payment receipt

The **Notification** called **Payment Received - Thank You** emails the customer a receipt when a Payment Entry is submitted. The app creates it switched off and never changes it afterwards. Switch it on and edit it there.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/notification-payment-received-dark.webp">
  <img src="../images/guides/notification-payment-received-light.webp" alt="The Payment Received - Thank You Notification in Desk, enabled, with channel Email, send alert on Submit, document type Payment Entry and a condition that starts doc.payment_type == Receive and doc.party_type == Customer">
</picture>

- It fires for a received payment from a customer whose mode of payment is in the list in its **Condition** (EFT, Bank Transfer and Paystack). Change the list there.
- It goes to the payment's **Contact Email**. A payment without one gets no receipt.
- Every Paystack payment carries the Paystack mode of payment, so webhook, reopened-link and reconciliation bookings all get a receipt.

<img src="../images/guides/email-receipt-light.webp" alt="The receipt email a customer gets after paying: a Payment Received heading, a receipt summary with the receipt number, date, payment method EFT, the sales invoice and the amount received, a Leave a Google review button, and the contact details">

A customer who switched off **Invoices and payments** in the portal's notification settings does not get the receipt. The invoice email and the card notice are always sent.

## 7. What can go wrong

| What you see | Why | What to do |
| :--- | :--- | :--- |
| No email, and a comment says the customer has no email | No contact email or customer email | Add an email to the contact |
| No email at all | The box is not ticked, or the customer is Commercial (orders) | Check the setting and the Customer Group |
| The customer got two emails | **Auto Send Invoice to Contact** is switched on | Switch it off |
| No receipt | The notification is off, the mode of payment is not in its list, or the payment has no Contact Email | Check the Notification's **Enabled**, **Condition** and the payment |
| The email shows `{{ ... }}` | You are reading the request's **Message** field, not the sent email | Open the sent email in the invoice's activity |

## 8. Related pages

- [Take a payment and send the pay link](take-a-payment.md)
- [Payment reminders and Service Paused](payment-reminders-and-service-pause.md)
