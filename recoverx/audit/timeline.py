"""
Agent Activity / Audit Timeline (Phase 15, Part 5).

Answers: "What happened, in order, for this pipeline run?" — as a list of
`AuditLog` entries (Phase 1's existing, previously-unused-by-any-pipeline
audit model — see `recoverx/models/audit_log.py`). This module is the first
place in the whole project that actually populates that model from a real
pipeline run; nothing here invents a new audit shape.

    RiskAssessment + DiagnosisResult + AgentResult + DecisionResult
    + GuardrailResult + PolicyDecision + SimulationResult
                            |
                    build_audit_timeline()
                            |
                    list[AuditLog]   (ordered oldest -> newest)

`new_state` on each entry is drawn from `RecoveryCase.ALLOWED_STATUSES`
(Phase 1) — a state vocabulary that was defined and validated in Phase 1 but,
per that module's own docstring, never had its transition rules enforced by
any later phase. This module is additive: it reuses that existing vocabulary
rather than inventing a parallel one.

Every entry is built entirely from fields already computed by earlier
stages — this module performs zero risk/diagnosis/decision/policy logic of
its own, exactly like the existing `recoverx.analytics.engine.summarize()`
and `recoverx.api.pipeline` orchestrator are "thin wiring, not new judgment."
"""
from typing import Optional

from recoverx.models.audit_log import AuditLog
from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.risk_engine.engine import RiskAssessment
from recoverx.diagnosis.engine import DiagnosisResult
from recoverx.agent.models import AgentResult
from recoverx.decision.engine import DecisionResult
from recoverx.guardrails.models import GuardrailResult
from recoverx.policy.engine import PolicyDecision
from recoverx.simulator.simulator import SimulationResult


def build_audit_timeline(
    transaction: Transaction,
    risk: RiskAssessment,
    diagnosis: DiagnosisResult,
    agent_result: AgentResult,
    decision: DecisionResult,
    guardrail: GuardrailResult,
    policy: PolicyDecision,
    simulation: SimulationResult,
    customer: Optional[Customer] = None,
) -> list[AuditLog]:
    """
    Build the ordered, human-readable audit trail for one pipeline run.
    Deterministic: same inputs always produce the same timeline (aside from
    each entry's own `created_at` timestamp, which — like every other model
    in this project — is wall-clock and therefore not asserted on directly
    by tests; see `recoverx/utils/validation.py:utc_now_iso`).
    """
    case_id = transaction.transaction_id
    events: list[AuditLog] = []
    previous_state: Optional[str] = None

    def add(event_type: str, actor: str, new_state: str, reason: str, metadata: dict) -> None:
        nonlocal previous_state
        events.append(
            AuditLog(
                case_id=case_id,
                event_type=event_type,
                actor=actor,
                previous_state=previous_state,
                new_state=new_state,
                reason=reason,
                metadata=metadata,
            )
        )
        previous_state = new_state

    add(
        "DETECT",
        "RISK_ENGINE",
        "DETECTED",
        f"Transaction {transaction.transaction_id} ({transaction.status}) detected for recovery review; "
        f"₹{risk.revenue_at_risk:,.2f} revenue at risk.",
        {
            "transaction_id": transaction.transaction_id,
            "amount": transaction.amount,
            "status": transaction.status,
            "revenue_at_risk": risk.revenue_at_risk,
        },
    )

    add(
        "RISK_ASSESSED",
        "RISK_ENGINE",
        "DIAGNOSING",
        f"Risk level: {risk.risk_level} (score {risk.risk_score}/100).",
        {"risk_score": risk.risk_score, "risk_level": risk.risk_level, "reasons": risk.reasons},
    )

    add(
        "AI_DIAGNOSIS",
        "AI_AGENT",
        "DIAGNOSED",
        f"{agent_result.diagnosis} — confidence {agent_result.confidence:.0%}.",
        {
            "diagnosis": agent_result.diagnosis,
            "confidence": agent_result.confidence,
            "evidence": agent_result.evidence,
            "reasoning": agent_result.reasoning,
            "provider": agent_result.provider,
        },
    )

    add(
        "DECISION",
        "DECISION_ENGINE",
        "DECIDING",
        f"Recommended action: {decision.recommended_action} "
        f"(recovery probability {decision.recovery_probability:.0%}, "
        f"expected net recovery ₹{decision.expected_net_recovery:,.2f}).",
        {
            "recommended_action": decision.recommended_action,
            "recovery_probability": decision.recovery_probability,
            "expected_net_recovery": decision.expected_net_recovery,
            "alternatives": [a.action for a in decision.alternatives],
        },
    )

    add(
        "POLICY",
        "POLICY_ENGINE",
        "POLICY_CHECK",
        f"{policy.decision}: " + ("; ".join(policy.policy_reasons) or "no reasons recorded"),
        {
            "decision": policy.decision,
            "requested_action": policy.requested_action,
            "final_action": policy.final_action,
            "allowed": policy.allowed,
            "blocked_rules": policy.blocked_rules,
        },
    )

    guardrail_new_state = "STOPPED" if guardrail.stopped else "ACTION_READY"
    add(
        "GUARDRAIL_CHECK",
        "GUARDRAILS",
        guardrail_new_state,
        (
            f"{guardrail.summary}: final action {guardrail.final_action}"
            + (f", stop reason {guardrail.stop_reason}" if guardrail.stopped else "")
        ),
        {
            "summary": guardrail.summary,
            "final_action": guardrail.final_action,
            "allowed": guardrail.allowed,
            "narrowed": guardrail.narrowed,
            "checks": [
                {"rule": c.rule, "passed": c.passed, "message": c.message} for c in guardrail.checks
            ],
        },
    )

    if guardrail.stopped:
        add(
            "ACTION",
            "SIMULATOR",
            "STOPPED",
            f"Not executed — {guardrail.stop_reason or 'guardrail/policy stopped the pipeline'}.",
            {"executed": False, "stop_reason": guardrail.stop_reason},
        )
        add(
            "PIPELINE",
            "GUARDRAILS",
            "STOPPED",
            f"Pipeline stopped: {guardrail.stop_reason or 'blocked by guardrails/policy'}.",
            {"stop_reason": guardrail.stop_reason},
        )
    else:
        add(
            "ACTION",
            "SIMULATOR",
            "ACTION_EXECUTED",
            simulation.message,
            {"action": simulation.action, "status": simulation.status, "simulation_id": simulation.simulation_id},
        )
        add(
            "VERIFY",
            "SIMULATOR",
            "VERIFYING",
            "Simulated payment succeeded." if simulation.success else "Simulated payment did not succeed.",
            {"success": simulation.success},
        )
        add(
            "MEASURE",
            "MEASUREMENT",
            "RECOVERED" if simulation.simulated_recovery_amount > 0 else "UNRECOVERED",
            f"₹{simulation.simulated_recovery_amount:,.2f} simulated recovery "
            f"(simulated cost ₹{simulation.simulated_cost:,.2f}).",
            {
                "simulated_recovery_amount": simulation.simulated_recovery_amount,
                "simulated_cost": simulation.simulated_cost,
            },
        )

    add(
        "AUDIT",
        "AUDIT",
        "AUDITED",
        "Audit trail recorded for this pipeline run.",
        {"event_count": len(events) + 1},
    )

    return events
