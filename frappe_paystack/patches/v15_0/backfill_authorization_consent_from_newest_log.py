"""Give the active card the consent its customer's newest card-saving payment recorded."""

from frappe_paystack.utils.authorization_consent import backfill_consent


def execute() -> None:
    result = backfill_consent()
    # A count only: no customer or card details in the log.
    print(
        f"Card consent backfill: {result['consented']} consented, {result['left']} left for a new tick."
    )
