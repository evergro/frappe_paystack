---
title: Take a payment and send the pay link
---
A customer pays an invoice through a Paystack pay link. You can create the link from the invoice in Desk, email it, show it as a QR code, or let the customer pay from the portal. Every link creates a **Paystack Payment Log** and a checkout page at `/paystack-checkout/<log>`. When Paystack confirms the money, the app books a Payment Entry and the invoice shows as paid.

To find it: Desk (`/app`) > **Sales Invoice** > open a submitted invoice that still owes money > **Paystack** button group. The same group is on **Sales Order** and **Dunning**.

## 1. Before you start

- Paystack is switched on for the company in **Paystack Gateway Setting** (**Enabled** ticked). On `evergro.local` it runs in **Test Mode**.
- The invoice is submitted and has an outstanding amount. A credit note or a paid invoice shows no **Paystack** button.
- Charging a saved card needs the **System Manager** or **Accounts Manager** role.

## 2. Create the link

1. Open the invoice. Select **Paystack** to open the menu.
2. Pick one of the four choices:

| Choice | What it does |
| :--- | :--- |
| **Pay now** | Creates the link and shows it in a dialog with a QR code, **Copy** and **Open**. |
| **Email payment link** | Creates the link and opens an email to the customer, ready to send. |
| **Partial payment** | Asks for an amount (never more than the outstanding amount), then shows or emails the link. |
| **Charge saved card** | Charges a card the customer already saved. See [Saved cards and recurring consent](saved-cards-and-recurring-consent.md). |

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/invoice-paystack-menu-dark.webp">
  <img src="../images/guides/invoice-paystack-menu-light.webp" alt="A submitted Sales Invoice in Desk with the Paystack button open, showing Pay now, Email payment link, Partial payment and Charge saved card">
</picture>

3. For **Pay now**, copy the link or scan the QR code with a phone. **Open** shows the page the customer will see.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/dialog-pay-now-dark.webp">
  <img src="../images/guides/dialog-pay-now-light.webp" alt="The Paystack payment link dialog with the checkout link, a QR code, the text Share this link with your customer to collect payment, and the Copy and Open buttons">
</picture>

If an open link already exists for the invoice, the same link is shown again instead of a second one.

A submitted invoice also gets a link and an email on its own when **Email a Payment Request When a Sales Invoice Is Submitted** is ticked. See [Customer emails and the payment message](customer-emails-and-the-payment-message.md).

## 3. Take a part payment

Pick **Partial payment**. The dialog opens with the whole outstanding amount filled in. Change **Amount** (it cannot be more than the outstanding amount), choose what happens **Then** (the first choice is **Open link**), and select **Continue**. The link bills only that amount, and the invoice stays open for the rest.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/dialog-partial-payment-dark.webp">
  <img src="../images/guides/dialog-partial-payment-light.webp" alt="The Partial payment dialog with an Amount field set to 800.00, the line Outstanding: R 800.00, a Then choice set to Open link and the Continue button">
</picture>

## 4. What the customer sees

The customer opens the link. They do not need to log in. The page shows the invoice number and date, each line, the amount due today, their name and email, and a **Payment method** card.

<img src="../images/guides/checkout-page-light.webp" alt="The Paystack checkout page for a guest: Your service with the invoice line Weekly Lawn Care and Total due today R 800.00, Your details with name and email, and Payment method with Add a new card selected and the note You'll enter your card in Paystack's secure window">

- They choose **Add a new card**. Paystack's secure window opens over the page and they enter the card there. The page never asks for card numbers itself.
- They can tick **Save my card details for future payments**. See [Saved cards and recurring consent](saved-cards-and-recurring-consent.md).
- When Paystack accepts the payment, the page confirms it and the app books the payment straight away.
- A customer who is logged in as a contact of the customer also sees their saved cards first, and an **Edit** link for their email, mobile and billing address.
- A guest with the link never sees or charges a saved card.

The same page works on a phone.

<img src="../images/guides/checkout-page-mobile-light.webp" alt="The checkout page on a phone, with the cards stacked: Your service, Your details, then Payment method with the Pay R 800.00 button at the bottom">

The checkout page has no dark theme, so there is only a light picture of it.

## 5. After the customer pays

1. The Payment Log moves to **Processed**, then **Completed** once the Payment Entry exists.
2. The Payment Request becomes **Paid** and the invoice shows **Paid**.
3. If the **Payment Received - Thank You** notification is switched on, the customer gets a receipt email.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/payment-log-completed-dark.webp">
  <img src="../images/guides/payment-log-completed-light.webp" alt="A Paystack Payment Log with status Completed, showing the linked invoice, the amount paid, the transaction id, the Paystack fee and the Payment Entry it booked">
</picture>

> **Note:** Paystack's webhook cannot reach `evergro.local`, so on the dev site a paid link stays **Pending** until something asks Paystack. The checkout does this itself after a successful payment. On production the webhook books it within seconds.

## 6. What can go wrong

| What you see | Why | What to do |
| :--- | :--- | :--- |
| No **Paystack** button on the invoice | The invoice is a draft, paid, or a credit note, or no gateway is enabled for its company | Submit the invoice, or enable the gateway in **Paystack Gateway Setting** |
| "This payment link can no longer be paid" | The log is settled, the link passed **Payment Link Validity (Hours)**, or the document was cancelled or paid another way | Create a new link. See [Clean up unpaid payment links](clean-up-unpaid-payment-links.md) |
| The customer paid but the invoice is still open | The webhook did not arrive or booking failed | See [Find lost payments with reconciliation](find-lost-payments-with-reconciliation.md) |
| "Payment link not found" | The link was removed because the invoice was paid another way | Create a new link if money is still owed |
| A card is declined | The bank refused it | The customer tries another card. Nothing is charged |

## 7. Related pages

- [Saved cards and recurring consent](saved-cards-and-recurring-consent.md)
- [Pay from the portal](pay-from-the-portal.md)
- [Customer emails and the payment message](customer-emails-and-the-payment-message.md)
