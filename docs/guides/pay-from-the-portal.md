---
title: Pay from the portal
---
A customer who logs in to the Evergro portal can pay an invoice without phoning the office. The portal does not take card details itself. It shows this app's checkout page inside the portal, so a customer pays the same way as with a pay link: with a saved card in one tap or with a new card in Paystack's secure window. This guide is for staff and developers. The customer's steps are in the portal's guide "Pay an invoice".

To find it, as a customer: portal (`/portal`) > **Account** > **Payments** > **Pay Current Invoice**, or select a **Due** or **Overdue** invoice in **Transactions**. The address is `/portal/account/payments/checkout?invoice=<invoice number>`.

<img src="../images/guides/portal-payments-light.webp" alt="The Your Payments page in the customer portal with three rows, Pay Current Invoice, Transactions and Active Card, and a Billing date card below with a date field">

## 1. Before you start

- The customer's login is linked to the Customer (the Customer's **Portal Users** table has the login). Without this the customer sees no saved cards.
- The customer has an unpaid invoice, and Paystack is enabled for the company in **Paystack Gateway Setting**.
- The portal app is installed on the same site. It needs `portal` and `frappe_paystack` together, because the checkout page is served by this app.

## 2. What happens when the customer opens it

1. The portal checks that the customer owns the invoice. It never trusts an invoice name from the browser.
2. It asks this app for a link with `make_payment_link_for_owner`, which makes the Payment Request as Administrator, because ERPNext only lets staff create one. If an open link exists, the portal uses the same one.
3. It shows `/paystack-checkout/<log>?embed=1` in a frame. The portal page and the checkout are on the same site, so the frame is same-origin.

<img src="../images/guides/portal-checkout-desktop-light.webp" alt="The checkout inside the customer portal on a laptop: the portal's green sidebar and a Secure Payment heading, Your service with Total due today R 800.00, Your details with an Edit link, and Payment method with the saved Visa ending 4081 selected and Add a new card below it">

The portal has no dark theme, so there is only a light picture.

The customer chooses a saved card (selected by default) or **Add a new card**, ticks the boxes that apply and selects **Pay**. For the consent box and the Paystack window see [Saved cards and recurring consent](saved-cards-and-recurring-consent.md). **Edit** changes the email, mobile and billing address, which the app saves to the customer's primary Contact and billing Address.

<img src="../images/guides/portal-checkout-mobile-light.webp" alt="The portal checkout on a phone: the invoice and total, the customer's details, and the saved card selected above the Pay button">

## 3. How the page talks to the portal

`?embed=1` removes the website navbar and footer. The page then posts messages to its parent, each with `source: "paystack-checkout"` and a `type`:

| Type | When | What the portal does |
| :--- | :--- | :--- |
| `height` | The page's height changes | Resizes the frame |
| `overlay` (`open` true or false) | Around the Paystack pop-up | Makes the frame fill the screen, then shrinks it |
| `result` (`status` `paid`) | After a payment | Shows **Payment received** |

Use **Inline** checkout mode. A **Hosted** redirect inside a frame is not supported.

> **Warning:** A change to `make_payment_link_for_owner`, `make_card_check_link` or these messages must keep the portal working. Check the portal's payments spec before you change them.

## 4. What the customer sees afterwards

A paid invoice shows as paid in **Transactions**, the Payment Log is **Completed**, and a receipt email can follow. See [Customer emails and the payment message](customer-emails-and-the-payment-message.md). If Paystack refuses the card, the window closes and the reason shows above the **Pay** button. Nothing is charged.

## 5. What can go wrong

| What you see | Why | What to do |
| :--- | :--- | :--- |
| No saved card is listed for a customer who has one | The login is not a **Portal User** on the Customer, or the card is expired or has no code | Add the login to **Portal Users** and check the card |
| **Nothing to pay** | The customer has no unpaid invoice | Nothing |
| The checkout does not work inside the frame | **Checkout Mode** is **Hosted**, which cannot run in a frame | Set **Checkout Mode** to **Inline** |
| The invoice stays unpaid after a successful payment | The webhook is late or failed | See [Find lost payments with reconciliation](find-lost-payments-with-reconciliation.md) |
| "This payment link can no longer be paid" | The invoice was paid another way, or the link expired or was removed | Check the invoice in Desk. Send a new link if money is still owed |

## 6. Related pages

- [Take a payment and send the pay link](take-a-payment.md)
- [Saved cards and recurring consent](saved-cards-and-recurring-consent.md)
