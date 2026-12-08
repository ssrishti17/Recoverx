"""
CheckoutSession model — the minimal representation of a checkout attempt
needed to support the abandonment-recovery workflow.

This is a NEW model, not an extension of the Phase 1 Transaction model:
Transaction has no time-based fields (checkout_started_at/last_activity_at),
and adding them there would touch verified Phase 1 code for a concept
(a checkout in progress) that Transaction was never meant to represent — a
Transaction is a completed attempt with a terminal-ish status, a checkout
session is a stateful thing that may still be ongoing.

Deliberately minimal: no device/session/geo fields, since nothing downstream
needs them yet and the Phase 8 brief explicitly warns against adding fields
"because they sound useful."
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from recoverx.utils.validation import require_non_empty_str, require_positive_number, require_non_negative_int

ALLOWED_PAYMENT_STATUSES = {"success", "failed"}  # None means "not attempted" -- see __post_init__


@dataclass
class CheckoutSession:
    checkout_id: str
    customer_id: str
    amount: float
    checkout_started_at: datetime
    last_activity_at: datetime
    currency: str = "INR"
    transaction_id: Optional[str] = None
    payment_attempted: bool = False
    payment_status: Optional[str] = None  # None | "success" | "failed"
    previous_recovery_attempts: int = 0
    is_simulated: bool = True

    def __post_init__(self) -> None:
        self.checkout_id = require_non_empty_str(self.checkout_id, "checkout_id")
        self.customer_id = require_non_empty_str(self.customer_id, "customer_id")
        self.amount = require_positive_number(self.amount, "amount")
        self.currency = require_non_empty_str(self.currency, "currency")

        if not isinstance(self.checkout_started_at, datetime) or self.checkout_started_at.tzinfo is None:
            raise ValueError("'checkout_started_at' must be a timezone-aware datetime")
        if not isinstance(self.last_activity_at, datetime) or self.last_activity_at.tzinfo is None:
            raise ValueError("'last_activity_at' must be a timezone-aware datetime")
        if self.last_activity_at < self.checkout_started_at:
            raise ValueError("'last_activity_at' cannot be before 'checkout_started_at'")

        if not isinstance(self.payment_attempted, bool):
            raise ValueError(f"'payment_attempted' must be a boolean, got: {self.payment_attempted!r}")

        # Consistency invariant: a status without an attempt (or vice versa)
        # is invalid/incomplete data and must be rejected, not guessed at.
        if self.payment_attempted and self.payment_status not in ALLOWED_PAYMENT_STATUSES:
            raise ValueError(
                "'payment_status' must be 'success' or 'failed' when payment_attempted is True, "
                f"got: {self.payment_status!r}"
            )
        if not self.payment_attempted and self.payment_status is not None:
            raise ValueError(
                "'payment_status' must be None when payment_attempted is False "
                f"(no attempt was made), got: {self.payment_status!r}"
            )

        self.previous_recovery_attempts = require_non_negative_int(
            self.previous_recovery_attempts, "previous_recovery_attempts"
        )
        if not isinstance(self.is_simulated, bool):
            raise ValueError(f"'is_simulated' must be a boolean, got: {self.is_simulated!r}")
