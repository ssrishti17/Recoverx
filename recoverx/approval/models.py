"""
HumanApprovalDecision — the minimal input a human reviewer provides when
approving or rejecting an escalated recovery case.
"""
from dataclasses import dataclass
from typing import Optional

from recoverx.utils.validation import require_non_empty_str


@dataclass
class HumanApprovalDecision:
    approver: str
    approved: bool
    reason: Optional[str] = None

    def __post_init__(self) -> None:
        self.approver = require_non_empty_str(self.approver, "approver")
        if not isinstance(self.approved, bool):
            raise ValueError(f"'approved' must be a boolean, got: {self.approved!r}")
