"""
RecoveryAction model.

`action_type` is restricted to the fixed catalogue agreed in the master spec —
the decision agent (built in a later phase) will only ever be able to choose
from this set, and the policy engine gates whether it can run.
`case_id` references RecoveryCase.case_id (business key).
"""
from dataclasses import dataclass
from typing import Optional

from recoverx.utils.validation import require_non_empty_str, require_non_negative_number

ALLOWED_ACTION_TYPES = {
    "RETRY_PAYMENT",
    "WAIT_AND_RETRY",
    "SEND_PAYMENT_LINK",
    "SEND_REMINDER",
    "OFFER_LIMITED_INCENTIVE",
    "ESCALATE_TO_HUMAN",
    "DO_NOT_CONTACT",
}

ALLOWED_STATUSES = {"pending", "approved", "rejected", "executed"}


@dataclass
class RecoveryAction:
    case_id: str
    action_type: str
    status: str = "pending"
    reason: Optional[str] = None
    expected_recovery: float = 0.0
    actual_recovery: float = 0.0
    executed_at: Optional[str] = None
    id: Optional[int] = None

    def __post_init__(self) -> None:
        self.case_id = require_non_empty_str(self.case_id, "case_id")
        if self.action_type not in ALLOWED_ACTION_TYPES:
            raise ValueError(
                f"'action_type' must be one of {sorted(ALLOWED_ACTION_TYPES)}, "
                f"got: {self.action_type!r}"
            )
        if self.status not in ALLOWED_STATUSES:
            raise ValueError(
                f"'status' must be one of {sorted(ALLOWED_STATUSES)}, got: {self.status!r}"
            )
        self.expected_recovery = require_non_negative_number(
            self.expected_recovery, "expected_recovery"
        )
        self.actual_recovery = require_non_negative_number(self.actual_recovery, "actual_recovery")
