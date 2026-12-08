"""
RecoveryCase model — the central object the future agent pipeline will operate on.
`transaction_id` references Transaction.transaction_id (business key).

`status` values are deliberately restricted to the state machine agreed on for
RecoverX. Phase 1 only needs to store and validate these — the transition rules
(which states can follow which) are enforced in a later phase, not here.
"""
from dataclasses import dataclass, field
from typing import Optional

from recoverx.utils.validation import (
    require_non_empty_str,
    require_non_negative_number,
    require_range,
    utc_now_iso,
)

ALLOWED_CASE_TYPES = {"payment_failure", "checkout_abandonment"}

ALLOWED_STATUSES = {
    "DETECTED",
    "DIAGNOSING",
    "DIAGNOSED",
    "DECIDING",
    "POLICY_CHECK",
    "WAITING_APPROVAL",
    "ACTION_READY",
    "ACTION_EXECUTED",
    "VERIFYING",
    "RECOVERED",
    "UNRECOVERED",
    "AUDITED",
    "STOPPED",
    "ESCALATED",
}


@dataclass
class RecoveryCase:
    case_id: str
    transaction_id: str
    case_type: str
    status: str = "DETECTED"
    risk_score: Optional[float] = None
    recovery_probability: Optional[float] = None
    expected_recovery: Optional[float] = None
    actual_recovery: float = 0.0
    id: Optional[int] = None
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def __post_init__(self) -> None:
        self.case_id = require_non_empty_str(self.case_id, "case_id")
        self.transaction_id = require_non_empty_str(self.transaction_id, "transaction_id")
        if self.case_type not in ALLOWED_CASE_TYPES:
            raise ValueError(
                f"'case_type' must be one of {sorted(ALLOWED_CASE_TYPES)}, got: {self.case_type!r}"
            )
        if self.status not in ALLOWED_STATUSES:
            raise ValueError(
                f"'status' must be one of {sorted(ALLOWED_STATUSES)}, got: {self.status!r}"
            )
        if self.risk_score is not None:
            self.risk_score = require_range(self.risk_score, 0, 100, "risk_score")
        if self.recovery_probability is not None:
            self.recovery_probability = require_range(
                self.recovery_probability, 0, 1, "recovery_probability"
            )
        if self.expected_recovery is not None:
            self.expected_recovery = require_non_negative_number(
                self.expected_recovery, "expected_recovery"
            )
        self.actual_recovery = require_non_negative_number(self.actual_recovery, "actual_recovery")
