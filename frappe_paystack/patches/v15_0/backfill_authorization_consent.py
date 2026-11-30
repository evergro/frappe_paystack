"""Copy recurring consent from the payment logs onto the cards they saved."""

from frappe_paystack.utils.authorization_consent import backfill_consent


def execute() -> None:
    result = backfill_consent()
    # A count only: no customer or card details in the log.
    print(f"Card consent backfill: {result['consented']} consented, {result['left']} left for a new tick.")
