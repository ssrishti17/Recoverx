"""
Customer model.

`id` is the internal database primary key (assigned on persistence, None before that).
`customer_id` is the external/business identifier used by every other model that
references a customer (e.g. Transaction.customer_id) — this mirrors how a real
merchant's customer ID would be used, and is what foreign keys point at.
"""
from dataclasses import dataclass, field
from typing import Optional

from recoverx.utils.validation import (
    require_non_empty_str,
    require_non_negative_int,
    utc_now_iso,
)

ALLOWED_SEGMENTS = {"high_value", "regular", "at_risk", "new", "unknown"}


@dataclass
class Customer:
    customer_id: str
    segment: str = "unknown"
    previous_successes: int = 0
    previous_failures: int = 0
    opted_out: bool = False
    id: Optional[int] = None
    created_at: str = field(default_factory=utc_now_iso)

    def __post_init__(self) -> None:
        self.customer_id = require_non_empty_str(self.customer_id, "customer_id")
        if self.segment not in ALLOWED_SEGMENTS:
            raise ValueError(
                f"'segment' must be one of {sorted(ALLOWED_SEGMENTS)}, got: {self.segment!r}"
            )
        self.previous_successes = require_non_negative_int(
            self.previous_successes, "previous_successes"
        )
        self.previous_failures = require_non_negative_int(
            self.previous_failures, "previous_failures"
        )
        if not isinstance(self.opted_out, bool):
            raise ValueError(f"'opted_out' must be a boolean, got: {self.opted_out!r}")
