"""Explainability result models (Phase 15, Part 2)."""
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class AlternativeScore:
    action: str
    score: float  # recovery_probability (0..1) from the Decision Engine, unless `note` is set
    selected: bool
    note: Optional[str] = None


@dataclass
class ExplanationResult:
    transaction_id: str
    headline: str
    selected_action: str
    stopped: bool
    stop_reason: Optional[str]
    reasons: list[str] = field(default_factory=list)
    alternatives: list[AlternativeScore] = field(default_factory=list)
