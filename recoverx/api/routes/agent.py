"""
Phase 15 — AI Agent API routes.

Intentionally thin, same discipline as `recoverx/api/routes/recovery.py`:
every route (1) maps a request schema to the domain models, (2) calls
`run_agent_recovery_pipeline()` — the ONE Phase 15 orchestration function —
and (3) maps the result to a response schema. No risk/diagnosis/decision/
policy/guardrail/explanation logic is duplicated here.

These routes are entirely NEW and ADDITIVE: nothing in
`recoverx/api/routes/recovery.py`, `.../analytics.py`, `.../whatif.py`, or
`.../evaluation.py` is imported, modified, or duplicated by this module.
Existing `/api/v1/recovery/*`, `/api/v1/analytics/*`, `/api/v1/whatif/*`, and
`/api/v1/evaluation/report` endpoints are completely unaffected.
"""
from fastapi import APIRouter, Depends, HTTPException

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.dataset.generator import generate_synthetic_dataset, DEFAULT_SEED
from recoverx.evaluation.agent_evaluation import evaluate_agent
from recoverx.guardrails.models import DEFAULT_MERCHANT_POLICY
from recoverx.api.agent_pipeline import run_agent_recovery_pipeline, AgentPipelineResult
from recoverx.api.agent_store import AGENT_RECENT_RESULTS
from recoverx.api.ratelimit import rate_limit
from recoverx.api.store import RECENT_CONTEXT  # lets the Razorpay route read the amount/currency
from recoverx.api.schemas.agent import (
    AgentAnalyzeRequest,
    AgentAnalyzeResponse,
    AgentResultResponse,
    AlternativeActionResponse,
    GuardrailCheckResponse,
    GuardrailResultResponse,
    ExplanationResponse,
    AlternativeScoreResponse,
    AuditEventResponse,
    MerchantPolicyResponse,
    AgentEvaluationReportResponse,
)
from recoverx.api.schemas.recovery import (
    RiskAssessmentResponse,
    DiagnosisResultResponse,
    DecisionResultResponse,
    ActionEstimateResponse,
    PolicyDecisionResponse,
    SimulationResultResponse,
)

router = APIRouter(prefix="/api/v1", tags=["agent"])

# Same synchronous-request safety margin as Phase 13's evaluation endpoint.
MAX_EVALUATION_CASES = 20_000


def _to_response(result: AgentPipelineResult) -> AgentAnalyzeResponse:
    return AgentAnalyzeResponse(
        transaction_id=result.transaction_id,
        risk=RiskAssessmentResponse(
            transaction_id=result.risk.transaction_id,
            risk_score=result.risk.risk_score,
            risk_level=result.risk.risk_level,
            revenue_at_risk=result.risk.revenue_at_risk,
            reasons=result.risk.reasons,
        ),
        diagnosis=DiagnosisResultResponse(
            transaction_id=result.diagnosis.transaction_id,
            root_cause=result.diagnosis.root_cause,
            confidence=result.diagnosis.confidence,
            evidence=result.diagnosis.evidence,
            eligible_for_recovery=result.diagnosis.eligible_for_recovery,
            explanation=result.diagnosis.explanation,
        ),
        agent=AgentResultResponse(
            transaction_id=result.agent.transaction_id,
            diagnosis=result.agent.diagnosis,
            confidence=result.agent.confidence,
            evidence=result.agent.evidence,
            recommended_action=result.agent.recommended_action,
            reasoning=result.agent.reasoning,
            alternative_actions=[
                AlternativeActionResponse(action=a.action, score=a.score)
                for a in result.agent.alternative_actions
            ],
            provider=result.agent.provider,
        ),
        decision=DecisionResultResponse(
            transaction_id=result.decision.transaction_id,
            recommended_action=result.decision.recommended_action,
            recovery_probability=result.decision.recovery_probability,
            expected_recovery=result.decision.expected_recovery,
            intervention_cost=result.decision.intervention_cost,
            expected_net_recovery=result.decision.expected_net_recovery,
            confidence=result.decision.confidence,
            reason=result.decision.reason,
            alternatives=[
                ActionEstimateResponse(
                    action=a.action,
                    recovery_probability=a.recovery_probability,
                    expected_recovery=a.expected_recovery,
                    intervention_cost=a.intervention_cost,
                    expected_net_recovery=a.expected_net_recovery,
                )
                for a in result.decision.alternatives
            ],
        ),
        policy=PolicyDecisionResponse(
            transaction_id=result.policy.transaction_id,
            decision=result.policy.decision,
            requested_action=result.policy.requested_action,
            final_action=result.policy.final_action,
            allowed=result.policy.allowed,
            policy_reasons=result.policy.policy_reasons,
            blocked_rules=result.policy.blocked_rules,
            modified=result.policy.modified,
            escalation_required=result.policy.escalation_required,
        ),
        guardrails=GuardrailResultResponse(
            transaction_id=result.guardrails.transaction_id,
            checks=[
                GuardrailCheckResponse(rule=c.rule, passed=c.passed, message=c.message)
                for c in result.guardrails.checks
            ],
            stopped=result.guardrails.stopped,
            stop_reason=result.guardrails.stop_reason,
            final_action=result.guardrails.final_action,
            allowed=result.guardrails.allowed,
            narrowed=result.guardrails.narrowed,
            summary=result.guardrails.summary,
        ),
        simulation=SimulationResultResponse(
            simulation_id=result.simulation.simulation_id,
            transaction_id=result.simulation.transaction_id,
            action=result.simulation.action,
            status=result.simulation.status,
            success=result.simulation.success,
            simulated_recovery_amount=result.simulation.simulated_recovery_amount,
            simulated_cost=result.simulation.simulated_cost,
            message=result.simulation.message,
            details=result.simulation.details,
            timestamp=result.simulation.timestamp,
        ),
        explanation=ExplanationResponse(
            transaction_id=result.explanation.transaction_id,
            headline=result.explanation.headline,
            selected_action=result.explanation.selected_action,
            stopped=result.explanation.stopped,
            stop_reason=result.explanation.stop_reason,
            reasons=result.explanation.reasons,
            alternatives=[
                AlternativeScoreResponse(action=a.action, score=a.score, selected=a.selected, note=a.note)
                for a in result.explanation.alternatives
            ],
        ),
        audit_timeline=[
            AuditEventResponse(
                case_id=event.case_id,
                event_type=event.event_type,
                actor=event.actor,
                previous_state=event.previous_state,
                new_state=event.new_state,
                reason=event.reason,
                metadata=event.metadata,
                created_at=event.created_at,
            )
            for event in result.audit_timeline
        ],
    )


@router.post("/agent/analyze", response_model=AgentAnalyzeResponse, dependencies=[Depends(rate_limit("analyze"))])
def analyze_with_agent(request: AgentAnalyzeRequest) -> AgentAnalyzeResponse:
    """
    Run the full Phase 15 pipeline (Risk -> AI Agent -> Decision -> Policy ->
    Guardrails -> Simulation -> Explainability -> Audit) for one transaction.
    Every action is SIMULATED and every step is bounded by the deterministic
    Policy Engine (Phase 5, unmodified) and the Guardrail layer (Phase 15,
    Part 3) — the AI Agent never executes anything itself.
    """
    try:
        customer = Customer(
            customer_id=request.customer.customer_id,
            segment=request.customer.segment,
            previous_successes=request.customer.past_success_count,
            previous_failures=request.customer.past_failure_count,
            opted_out=request.customer.opted_out,
        )
        transaction = Transaction(
            transaction_id=request.transaction.transaction_id,
            customer_id=request.transaction.customer_id,
            amount=request.transaction.amount,
            currency=request.transaction.currency,
            payment_method=request.transaction.payment_method,
            status=request.transaction.status,
            failure_reason=request.transaction.failure_reason,
            retry_count=request.transaction.retry_count,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    result = run_agent_recovery_pipeline(transaction, customer)
    AGENT_RECENT_RESULTS[transaction.transaction_id] = result
    RECENT_CONTEXT[transaction.transaction_id] = (transaction, customer)

    return _to_response(result)


@router.get("/agent/policy/config", response_model=MerchantPolicyResponse)
def get_merchant_policy_config() -> MerchantPolicyResponse:
    """
    Return the current merchant recovery policy (Phase 15, Part 4) defaults.
    Read-only for now — the spec asks the UI to be able to *display* these
    settings; per-merchant editing is out of scope for this phase.
    """
    policy = DEFAULT_MERCHANT_POLICY
    return MerchantPolicyResponse(
        max_retries=policy.max_retries,
        min_recovery_probability=policy.min_recovery_probability,
        min_expected_recovery_value=policy.min_expected_recovery_value,
        allowed_actions=sorted(policy.allowed_actions),
        customer_opt_out_protection=policy.customer_opt_out_protection,
        automatic_action_enabled=policy.automatic_action_enabled,
    )


@router.get("/agent/evaluation/report", response_model=AgentEvaluationReportResponse, dependencies=[Depends(rate_limit("evaluation"))])
def get_agent_evaluation_report(n: int = 5000, seed: int = DEFAULT_SEED) -> AgentEvaluationReportResponse:
    """
    Batch Revenue Recovery Evaluation (Phase 15, Part 6/7): generate `n`
    synthetic transactions (the SAME Phase 13 generator, unmodified) and run
    every one through the real Phase 15 pipeline. Every number below comes
    from actually running that pipeline `n` times — never invented. See
    `recoverx/evaluation/agent_evaluation.py`'s module docstring for exactly
    why Precision/Recall/F1/ROC-AUC are deliberately NOT included.
    """
    if n <= 0:
        raise HTTPException(status_code=422, detail="'n' must be a positive integer.")
    if n > MAX_EVALUATION_CASES:
        raise HTTPException(
            status_code=422, detail=f"'n' must not exceed {MAX_EVALUATION_CASES} for a synchronous request."
        )

    cases = generate_synthetic_dataset(n=n, seed=seed)
    report = evaluate_agent([(c.transaction, c.customer) for c in cases])

    return AgentEvaluationReportResponse(
        total_cases=report.total_cases,
        total_revenue_at_risk=report.total_revenue_at_risk,
        eligible_cases=report.eligible_cases,
        recovery_attempts=report.recovery_attempts,
        successful_recoveries=report.successful_recoveries,
        recovery_rate=report.recovery_rate,
        revenue_recovered=report.revenue_recovered,
        revenue_recovery_percentage=report.revenue_recovery_percentage,
        blocked_actions=report.blocked_actions,
        customer_opt_outs=report.customer_opt_outs,
        stopped_cases=report.stopped_cases,
        average_recovery_value=report.average_recovery_value,
    )


@router.get("/agent/{transaction_id}", response_model=AgentAnalyzeResponse)
def get_agent_result(transaction_id: str) -> AgentAnalyzeResponse:
    """Retrieve the most recent Phase 15 pipeline result for a transaction
    analyzed via POST /agent/analyze in this same running process. Same
    process-lifetime-only tradeoff as GET /recovery/{transaction_id}."""
    result = AGENT_RECENT_RESULTS.get(transaction_id)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"No agent result found for transaction_id={transaction_id!r} "
            f"(either it was never analyzed, or the server has restarted since).",
        )
    return _to_response(result)


@router.get("/agent/{transaction_id}/explain", response_model=ExplanationResponse)
def explain_agent_result(transaction_id: str) -> ExplanationResponse:
    """"Why did the agent choose this?" (Phase 15, Part 2) for a
    previously-analyzed transaction."""
    result = AGENT_RECENT_RESULTS.get(transaction_id)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"No agent result found for transaction_id={transaction_id!r}.",
        )
    return ExplanationResponse(
        transaction_id=result.explanation.transaction_id,
        headline=result.explanation.headline,
        selected_action=result.explanation.selected_action,
        stopped=result.explanation.stopped,
        stop_reason=result.explanation.stop_reason,
        reasons=result.explanation.reasons,
        alternatives=[
            AlternativeScoreResponse(action=a.action, score=a.score, selected=a.selected, note=a.note)
            for a in result.explanation.alternatives
        ],
    )


@router.get("/agent/{transaction_id}/audit-timeline", response_model=list[AuditEventResponse])
def get_agent_audit_timeline(transaction_id: str) -> list[AuditEventResponse]:
    """Agent Activity / Audit Timeline (Phase 15, Part 5) for a
    previously-analyzed transaction."""
    result = AGENT_RECENT_RESULTS.get(transaction_id)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"No agent result found for transaction_id={transaction_id!r}.",
        )
    return [
        AuditEventResponse(
            case_id=event.case_id,
            event_type=event.event_type,
            actor=event.actor,
            previous_state=event.previous_state,
            new_state=event.new_state,
            reason=event.reason,
            metadata=event.metadata,
            created_at=event.created_at,
        )
        for event in result.audit_timeline
    ]
