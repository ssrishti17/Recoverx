"""
Transaction model.

`customer_id` here is a *reference* to Customer.customer_id (the business key),
not the customer's internal database id — this is what lets a Transaction and a
Customer be linked without either object needing to know about the database.
"""
from dataclasses import dataclass, field
from typing import Optional

from recoverx.utils.validation import (
    require_non_empty_str,
    require_positive_number,
    require_non_negative_int,
    utc_now_iso,
)

ALLOWED_STATUSES = {"success", "failed", "pending"}
# "unknown" added in Phase 8: a checkout abandoned before any payment attempt
# genuinely has no payment method on record. Inventing one (e.g. defaulting
# to "card") would fabricate evidence the diagnosis/decision engines then
# treat as real. This is additive only — every previously-valid value is
# still valid, so no existing behavior changes.
ALLOWED_PAYMENT_METHODS = {"card", "upi", "netbanking", "wallet", "unknown"}


@dataclass
class Transaction:
    transaction_id: str
    customer_id: str
    amount: float
    payment_method: str
    status: str
    currency: str = "INR"
    failure_reason: Optional[str] = None
    retry_count: int = 0
    is_simulated: bool = True
    id: Optional[int] = None
    created_at: str = field(default_factory=utc_now_iso)

    def __post_init__(self) -> None:
        self.transaction_id = require_non_empty_str(self.transaction_id, "transaction_id")
        self.customer_id = require_non_empty_str(self.customer_id, "customer_id")
        self.amount = require_positive_number(self.amount, "amount")
        self.currency = require_non_empty_str(self.currency, "currency")
        if self.payment_method not in ALLOWED_PAYMENT_METHODS:
            raise ValueError(
                f"'payment_method' must be one of {sorted(ALLOWED_PAYMENT_METHODS)}, "
                f"got: {self.payment_method!r}"
            )
        if self.status not in ALLOWED_STATUSES:
            raise ValueError(
                f"'status' must be one of {sorted(ALLOWED_STATUSES)}, got: {self.status!r}"
            )
        if self.status == "failed" and not self.failure_reason:
            raise ValueError("'failure_reason' is required when status is 'failed'")
        self.retry_count = require_non_negative_int(self.retry_count, "retry_count")
        if not isinstance(self.is_simulated, bool):
            raise ValueError(f"'is_simulated' must be a boolean, got: {self.is_simulated!r}")
