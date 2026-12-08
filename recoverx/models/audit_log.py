"""
AuditLog model — append-only record of every state transition.
`metadata` is stored as a plain dict here; the database layer is responsible for
serializing it (e.g. to JSON text) since SQLite has no native JSON type.
"""
from dataclasses import dataclass, field
from typing import Optional

from recoverx.utils.validation import require_non_empty_str, utc_now_iso


@dataclass
class AuditLog:
    case_id: str
    event_type: str
    actor: str
    previous_state: Optional[str] = None
    new_state: Optional[str] = None
    reason: Optional[str] = None
    metadata: dict = field(default_factory=dict)
    id: Optional[int] = None
    created_at: str = field(default_factory=utc_now_iso)

    def __post_init__(self) -> None:
        self.case_id = require_non_empty_str(self.case_id, "case_id")
        self.event_type = require_non_empty_str(self.event_type, "event_type")
        self.actor = require_non_empty_str(self.actor, "actor")
        if not isinstance(self.metadata, dict):
            raise ValueError(f"'metadata' must be a dict, got: {self.metadata!r}")
