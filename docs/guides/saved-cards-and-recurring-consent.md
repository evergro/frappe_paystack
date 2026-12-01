---
title: Saved cards and recurring consent
---
When a customer pays by card, Paystack can give the app a reusable token for that card. The app stores it as a **Paystack Customer Authorization**. Staff can then charge it with **Charge saved card**, and the customer can pay in one tap. A card can also carry **recurring consent**: the customer's tick that lets us charge it automatically. Only a card with that consent is ever charged without the customer present. See [Auto-charge on the due date](auto-charge-on-the-due-date.md).

To find it: Desk (`/app`) > **Paystack Customer Authorization**, or the **Paystack** button group on an invoice > **Charge saved card**.

## 1. How a card gets saved

1. The customer opens a pay link and chooses **Add a new card**.
2. They tick **Save my card details for future payments**.
3. A second box appears and must be ticked before **Pay** works: "I authorise Evergro to charge this card automatically for my subscription invoices on their due date, and for any invoice or order that becomes overdue, until I remove the card or cancel."
4. They pay in Paystack's secure window.

<img src="../images/guides/checkout-consent-light.webp" alt="The checkout page with Add a new card selected, the Save my card details for future payments box ticked, a second unticked box asking the customer to authorise Evergro to charge the card automatically, and a greyed out Pay R 800.00 button">

The **Pay** button stays grey until the consent box is ticked. The same box shows on a subscription's first invoice (it then names the monthly amount too) and on the portal's card check. Paying with a card that is already saved shows no box.

When the payment settles, Paystack returns the authorization. The app keeps it only when it is reusable, is on the card channel and carries both a code and a signature. The consent, the time it was given and the exact words the customer saw are stored on the card.

## 2. See a saved card

Open **Paystack Customer Authorization** and select a card. It shows the brand, last four digits, expiry, bank and whether it is active, reusable and has **Recurring Payment Consent**.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/saved-card-form-dark.webp">
  <img src="../images/guides/saved-card-form-light.webp" alt="A Paystack Customer Authorization in Desk titled Visa 4081 with the customer, company, Active, Reusable and Default ticked, the Instrument section with channel, card type, last four digits and expiry, and the Recurring Consent section">
</picture>

> **Warning:** Paystack's authorization code is a Password field. The app never shows it, returns it or logs it. Do not copy it anywhere.

A card saved on a one-off payment, or by the portal's card check, has no recurring consent unless the customer ticked the box. Consent is only ever added. A later one-off payment with the same card keeps the consent it already had.

## 3. Charge a saved card by hand

1. Open the unpaid invoice (or order, or Dunning) in Desk.
2. Select **Paystack** > **Charge saved card**.
3. Pick the **Card** and check the **Amount**. It starts at the outstanding amount.
4. Select **Charge**.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../images/guides/dialog-charge-saved-card-dark.webp">
  <img src="../images/guides/dialog-charge-saved-card-light.webp" alt="The Charge a saved card dialog with a Card choice set to Visa 4081, an Amount of 800.00, the line Outstanding R 800.00 and a Charge button">
</picture>

The card is charged on the server with no pop-up. A decline marks the Payment Log **Failed** and shows Paystack's message. A card that needs the customer present is refused. The app checks first that no other collection is open or settled on the document, so a customer is never charged twice.

Only cards that are active, reusable and not past their expiry month are offered.

## 4. What the customer sees

- At checkout, a logged-in customer sees their saved cards first, with the first one selected, then **Add a new card**. **Pay** charges the chosen card with no pop-up.
- A guest with the link never sees a saved card.

<img src="../images/guides/checkout-saved-card-light.webp" alt="The checkout page for a logged-in customer: Payment method lists a selected Visa ending 4081 expiring 12/30 marked Saved card, then Add a new card, then the Pay R 800.00 button">

## 5. What can go wrong

| What you see | Why | What to do |
| :--- | :--- | :--- |
| "No saved cards" when you pick **Charge saved card** | The customer has never paid by card, or their cards are inactive or expired | Send a pay link and ask the customer to save a card |
| A saved card does not appear at checkout for a customer who is logged in | The login is not a **Portal User** on the Customer | Add the login to the Customer's **Portal Users** table. See the portal's guide on linking a login to a customer |
| The charge is declined | The bank refused it or the card needs the customer present | Read the Payment Log's **Errors** field, then send a pay link |
| The card is never charged automatically | It has no recurring consent | Ask the customer to save the card again with the box ticked |

## 6. Related pages

- [Auto-charge on the due date](auto-charge-on-the-due-date.md)
- [Take a payment and send the pay link](take-a-payment.md)
- [Pay from the portal](pay-from-the-portal.md)
