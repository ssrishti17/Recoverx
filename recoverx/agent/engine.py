"""
AI Diagnosis / Reasoning Agent (Phase 15, Part 1).

Answers: "What does an AI-style reasoning layer conclude about this case, and
what does it recommend?" — while reusing the existing, verified Diagnosis
Engine (Phase 3) and Decision Engine (Phase 4) for every substantive judgment.

    Transaction + Customer + RiskAssessment + DiagnosisResult + DecisionResult
                            |
                        run_agent()
                            |
                        AgentResult

CRITICAL DESIGN RULE (per the buildathon spec): this module does NOT
reimplement diagnosis or top-pick action selection. `AgentResult.diagnosis`
and `.confidence` are `DiagnosisResult.root_cause`/`.confidence` verbatim;
`AgentResult.recommended_action` and `.alternative_actions` are
`DecisionResult.recommended_action`/`.alternatives` verbatim (mapped to the
requested field names). The ONLY new content this module adds is the
free-text `reasoning` narrative, produced by a pluggable, swappable
`ReasoningProvider` (see `recoverx/agent/provider.py`) — deterministic and
offline by default, with no fabricated evidence and no invented action.

This keeps the architecture's core invariant intact: "AI recommends;
deterministic guardrails control what the AI is allowed to do." The Decision
Engine's recommendation flows through here UNCHANGED to the Policy/Guardrail
layer — this module never has the authority to alter it.
"""
from typing import Optional

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.risk_engine.engine import RiskAssessment
from recoverx.diagnosis.engine import DiagnosisResult
from recoverx.decision.engine import DecisionResult
from recoverx.agent.models import AgentResult, AlternativeAction
from recoverx.agent.provider import ReasoningProvider, get_default_provider


def run_agent(
    transaction: Transaction,
    diagnosis: DiagnosisResult,
    decision: DecisionResult,
    customer: Optional[Customer] = None,
    risk: Optional[RiskAssessment] = None,
    provider: Optional[ReasoningProvider] = None,
) -> AgentResult:
    """
    Build the structured AI Agent result for one transaction.

    `diagnosis` and `decision` are the caller's already-computed
    `diagnose()`/`decide()` results — this function never calls those
    engines itself, so an orchestrator (or a test) is always free to inspect
    them independently and know they are byte-for-byte the same objects the
    rest of the pipeline sees. `risk` is optional context passed through to
    the reasoning provider only (never changes diagnosis/confidence/action).
    """
    reasoning_provider = provider or get_default_provider()

    # `risk` defaults to a zero-value placeholder only for the reasoning
    # provider's benefit when a caller genuinely has none available; every
    # real orchestrator call always supplies the actual RiskAssessment.
    effective_risk = risk
    if effective_risk is None:
        effective_risk = RiskAssessment(
            transaction_id=transaction.transaction_id,
            risk_score=0,
            risk_level="LOW",
            revenue_at_risk=0.0,
            reasons=["No risk assessment was supplied to the agent."],
        )

    reasoning = reasoning_provider.generate_reasoning(
        transaction, customer, effective_risk, diagnosis, decision
    )

    alternative_actions = [
        AlternativeAction(action=alt.action, score=alt.recovery_probability)
        for alt in decision.alternatives
    ]

    return AgentResult(
        transaction_id=transaction.transaction_id,
        diagnosis=diagnosis.root_cause,
        confidence=diagnosis.confidence,
        evidence=list(diagnosis.evidence),
        recommended_action=decision.recommended_action,
        reasoning=reasoning,
        alternative_actions=alternative_actions,
        provider=reasoning_provider.name,
    )
