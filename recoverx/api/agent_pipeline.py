"""
AI Agent pipeline orchestrator (Phase 15).

This is the Phase 15 counterpart of `recoverx/api/pipeline.py`'s
`run_recovery_pipeline()` — the ONE place that wires the Phase 15 additions
(AI Agent, Guardrails, Explainability, Audit Timeline) together with the
existing, UNMODIFIED Phase 1-14 engines, in the exact order the buildathon
spec's architecture diagram requires:

    RISK -> AI AGENT -> DECISION -> POLICY -> GUARDRAILS -> SIMULATOR
                                                    |
                                          EXPLAINABILITY + AUDIT

`run_recovery_pipeline()` itself is never called or modified by this module
— Phases 1-14's existing API routes, tests, and behavior are completely
unaffected. This is a new, additive orchestrator, not a replacement.

CRITICAL SAFETY INVARIANT (same as Phase 6): the Simulator is only ever
called with a `PolicyDecision` whose `final_action` reflects what the
deterministic Policy Engine AND the Guardrail layer both allow — never the
AI Agent's raw `recommended_action`. See `_effective_policy_decision()`.
"""
from dataclasses import dataclass
from typing import Optional

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.risk_engine.engine import assess_risk, RiskAssessment
from recoverx.diagnosis.engine import diagnose, DiagnosisResult
from recoverx.decision.engine import decide, DecisionResult
from recoverx.policy.engine import evaluate_policy, PolicyDecision
from recoverx.simulator.simulator import simulate, SimulationResult
from recoverx.agent.engine import run_agent
from recoverx.agent.models import AgentResult
from recoverx.guardrails.engine import evaluate_guardrails
from recoverx.guardrails.models import GuardrailResult, MerchantRecoveryPolicy, DEFAULT_MERCHANT_POLICY
from recoverx.explainability.engine import explain
from recoverx.explainability.models import ExplanationResult
from recoverx.audit.timeline import build_audit_timeline
from recoverx.models.audit_log import AuditLog


@dataclass
class AgentPipelineResult:
    transaction_id: str
    risk: RiskAssessment
    diagnosis: DiagnosisResult
    agent: AgentResult
    decision: DecisionResult
    policy: PolicyDecision
    guardrails: GuardrailResult
    simulation: SimulationResult
    explanation: ExplanationResult
    audit_timeline: list[AuditLog]


def _effective_policy_decision(policy: PolicyDecision, guardrails: GuardrailResult) -> PolicyDecision:
    """
    Fold the Guardrail layer's (possibly further-narrowed) final action into
    a `PolicyDecision`-shaped object, so the existing, UNMODIFIED
    `simulate()` (Phase 6) can be called exactly as it always has been —
    trusting `final_action`/`allowed`, never re-deciding anything. When
    guardrails did not narrow the action further, this is simply `policy`
    unchanged (no new object needed).
    """
    if not guardrails.narrowed:
        return policy
    extra_reason = f"Guardrail layer: stopped ({guardrails.stop_reason})."
    return PolicyDecision(
        transaction_id=policy.transaction_id,
        decision="BLOCK",
        requested_action=policy.requested_action,
        final_action=guardrails.final_action,
        allowed=guardrails.allowed,
        policy_reasons=[*policy.policy_reasons, extra_reason],
        blocked_rules=[*policy.blocked_rules, guardrails.stop_reason or "GUARDRAIL_STOP"],
        modified=policy.modified,
        escalation_required=(guardrails.final_action == "ESCALATE_TO_HUMAN"),
    )


def run_agent_recovery_pipeline(
    transaction: Transaction,
    customer: Optional[Customer] = None,
    merchant_policy: MerchantRecoveryPolicy = DEFAULT_MERCHANT_POLICY,
) -> AgentPipelineResult:
    """
    Run the full Phase 15 AI-agent-enhanced pipeline for one transaction:

        Risk -> AI Agent -> Decision -> Policy -> Guardrails -> Simulator
        -> Explainability -> Audit Timeline

    Reuses `assess_risk`, `diagnose`, `decide`, and `evaluate_policy` exactly
    as `run_recovery_pipeline()` does — no risk/diagnosis/decision/policy
    logic is duplicated here or anywhere in Phase 15.
    """
    risk = assess_risk(transaction, customer)
    diagnosis = diagnose(transaction, customer, risk)
    decision = decide(transaction, diagnosis, customer, risk)
    agent_result = run_agent(transaction, diagnosis, decision, customer, risk)
    policy = evaluate_policy(transaction, decision, customer, diagnosis, risk)
    guardrails = evaluate_guardrails(transaction, diagnosis, decision, policy, customer, merchant_policy)

    effective_policy = _effective_policy_decision(policy, guardrails)
    simulation = simulate(effective_policy, transaction, customer, decision)

    explanation = explain(diagnosis, decision, guardrails)
    audit_timeline = build_audit_timeline(
        transaction, risk, diagnosis, agent_result, decision, guardrails, policy, simulation, customer
    )

    return AgentPipelineResult(
        transaction_id=transaction.transaction_id,
        risk=risk,
        diagnosis=diagnosis,
        agent=agent_result,
        decision=decision,
        policy=policy,
        guardrails=guardrails,
        simulation=simulation,
        explanation=explanation,
        audit_timeline=audit_timeline,
    )
