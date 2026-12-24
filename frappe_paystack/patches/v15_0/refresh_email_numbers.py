"""Keep amounts, dates and numbers on one line in the stored receipt, payment request and staff emails.

The wording patch already rewrites only what staff have not changed, and is safe to run twice.
"""

from frappe_paystack.patches.v15_0.refresh_email_wording import execute

__all__ = ["execute"]
