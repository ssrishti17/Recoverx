"""
AI Agent result models (Phase 15).

`AgentResult` is the structured output the buildathon spec asks for:

    {
      "diagnosis": "...",
      "confidence": 0.91,
      "evidence": [...],
      "recommended_action": "...",
      "reasoning": "...",
      "alternative_actions": [{"action": "...", "score": 0.71}, ...]
    }

Every field is populated from the REAL Diagnosis Engine (Phase 3) and
Decision Engine (Phase 4) outputs — see `recoverx/agent/engine.py`. Nothing
here invents evidence, a probability, or an action that those two engines
did not already compute.
"""
from dataclasses import dataclass, field


@dataclass
class AlternativeAction:
    action: str
    score: float  # the Decision Engine's recovery_probability for this action, 0..1


@dataclass
class AgentResult:
    transaction_id: str
    diagnosis: str  # the Diagnosis Engine's root_cause, unchanged
    confidence: float  # the Diagnosis Engine's confidence, unchanged (0..1)
    evidence: list[str] = field(default_factory=list)
    recommended_action: str = ""
    reasoning: str = ""
    alternative_actions: list[AlternativeAction] = field(default_factory=list)
    provider: str = "deterministic"  # which ReasoningProvider produced `reasoning`
