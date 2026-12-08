"""
Recovery API routes.

This module is intentionally THIN: every route just (1) maps a request schema
to the domain models from Phase 1, (2) calls run_recovery_pipeline() — the
ONLY orchestration function — and (3) maps the result to a response schema.
No risk/diagnosis/decision/policy logic is duplicated here. If you find
yourself writing an `if` statement here that decides an action or a score,
that logic belongs in an engine, not in this file.

Requires `fastapi` and `pydantic` to be installed — see README "Phase 7"
section for install/run instructions.
"""
from typing import Optional

from fastapi import APIRouter, HTTPException

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.checkout.models import CheckoutSession
from recoverx.approval.models import HumanApprovalDecision
from recoverx.approval.engine import apply_human_approval
from recoverx.api.pipeline import (
    run_recovery_pipeline,
    run_checkout_abandonment_pipeline,
    PipelineResult,
)
from recoverx.api.schemas.recovery import (
    RecoveryAnalyzeRequest,
    RecoveryAnalyzeResponse,
    RiskAssessmentResponse,
    DiagnosisResultResponse,
    DecisionResultResponse,
    ActionEstimateResponse,
    PolicyDecisionResponse,
    SimulationResultResponse,
    CheckoutAbandonmentRequest,
    CheckoutAbandonmentResponse,
    AbandonmentAssessmentResponse,
    ApprovalRequest,
    PendingApprovalResponse,
)

router = APIRouter(prefix="/api/v1", tags=["recovery"])

# In-memory store of every analyzed pipeline result, for retrieval and
# analytics. Deliberately NOT SQLite: Phase 1's schema has no columns for a
# full pipeline result, and per the Phase 7 instructions we do not redesign
# the Phase 1 database to force this in. Results only live for the lifetime
# of the running process — documented in the README, not hidden.
# Phase 11: this store moved to recoverx/api/store.py so the new analytics
# route can read it too. Aliased below to keep the rest of this file unchanged.
from recoverx.api.store import RECENT_RESULTS as _RECENT_RESULTS, RECENT_CONTEXT as _RECENT_CONTEXT


def _to_response(result: PipelineResult) -> RecoveryAnalyzeResponse:
    return RecoveryAnalyzeResponse(
        transaction_id=result.transaction_id,
        **_pipeline_result_to_fields(result),
    )


@router.post("/recovery/analyze", response_model=RecoveryAnalyzeResponse)
def analyze_recovery(request: RecoveryAnalyzeRequest) -> RecoveryAnalyzeResponse:
    """
    Run the full RecoverX pipeline (Risk -> Diagnosis -> Decision -> Policy ->
    Simulation) for one transaction. All results are SIMULATED — no real
    payment, message, or ticket is ever created. See `simulation.message` on
    the response, which always says so explicitly.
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
        # Domain model validation (Phase 1) is never bypassed by the API layer.
        raise HTTPException(status_code=422, detail=str(exc))

    result = run_recovery_pipeline(transaction, customer)
    _RECENT_RESULTS[transaction.transaction_id] = result
    _RECENT_CONTEXT[transaction.transaction_id] = (transaction, customer)

    return _to_response(result)


# --- Phase 10 addition: human approval (list pending) ---
#
# IMPORTANT: this route MUST be registered before GET /recovery/{transaction_id}
# below. FastAPI/Starlette matches routes in registration order, not by
# specificity — if /recovery/{transaction_id} were registered first, a
# request for /recovery/pending-approvals would match it instead, with
# transaction_id="pending-approvals", and 404 (this was a real bug found and
# fixed during Phase 10 verification: the original placement had this route
# defined AFTER the dynamic route, causing exactly that collision).
@router.get("/recovery/pending-approvals", response_model=list[PendingApprovalResponse])
def list_pending_approvals() -> list[PendingApprovalResponse]:
    """
    List recently-analyzed cases still awaiting human approval (i.e. Policy
    set escalation_required=True and no approve/reject has been submitted
    yet). Reads from the same in-memory store as GET /recovery/{id} — same
    process-lifetime scope, documented above.
    """
    pending = []
    for transaction_id, result in _RECENT_RESULTS.items():
        if result.policy.escalation_required:
            pending.append(
                PendingApprovalResponse(
                    transaction_id=transaction_id,
                    requested_action=result.policy.requested_action,
                    escalation_reasons=result.policy.policy_reasons,
                    risk_level=result.risk.risk_level,
                    revenue_at_risk=result.risk.revenue_at_risk,
                )
            )
    return pending


@router.get("/recovery/{transaction_id}", response_model=RecoveryAnalyzeResponse)
def get_recovery_result(transaction_id: str) -> RecoveryAnalyzeResponse:
    """
    Retrieve the most recent pipeline result for a transaction that was
    previously analyzed via POST /recovery/analyze, in this same running
    process. Not backed by SQLite (see _RECENT_RESULTS docstring above) —
    restart the server and prior results are gone. This is a documented
    limitation, not an oversight: Phase 1's schema has no columns for a full
    pipeline result yet, and we chose not to redesign it in this phase.
    """
    result = _RECENT_RESULTS.get(transaction_id)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"No recovery result found for transaction_id={transaction_id!r} "
            f"(either it was never analyzed, or the server has restarted since).",
        )
    return _to_response(result)


# --- Phase 8 addition: checkout abandonment ---

def _pipeline_result_to_fields(result: PipelineResult) -> dict:
    """Shared mapping from a PipelineResult to the response sub-schema fields
    used by both /recovery/analyze and /recovery/checkout-abandonment/analyze
    — avoids duplicating the field-by-field mapping logic in two routes."""
    return dict(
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
    )


@router.post("/recovery/checkout-abandonment/analyze", response_model=CheckoutAbandonmentResponse)
def analyze_checkout_abandonment(request: CheckoutAbandonmentRequest) -> CheckoutAbandonmentResponse:
    """
    Run the checkout-abandonment workflow for one checkout session, via the
    SAME run_checkout_abandonment_pipeline() used by the pure-Python core —
    no business logic is duplicated here. If the checkout is not an active
    recovery opportunity (still active, already completed, or a failed
    payment attempt belonging to the failed-payment workflow instead), the
    engine fields on the response are omitted (None) since no engine ran.
    """
    try:
        customer = None
        if request.customer is not None:
            customer = Customer(
                customer_id=request.customer.customer_id,
                segment=request.customer.segment,
                previous_successes=request.customer.past_success_count,
                previous_failures=request.customer.past_failure_count,
                opted_out=request.customer.opted_out,
            )
        checkout = CheckoutSession(
            checkout_id=request.checkout.checkout_id,
            customer_id=request.checkout.customer_id,
            amount=request.checkout.amount,
            currency=request.checkout.currency,
            transaction_id=request.checkout.transaction_id,
            checkout_started_at=request.checkout.checkout_started_at,
            last_activity_at=request.checkout.last_activity_at,
            payment_attempted=request.checkout.payment_attempted,
            payment_status=request.checkout.payment_status,
            previous_recovery_attempts=request.checkout.previous_recovery_attempts,
        )
    except ValueError as exc:
        # Domain model validation (Phase 1/Phase 8) is never bypassed by the API layer.
        raise HTTPException(status_code=422, detail=str(exc))

    result = run_checkout_abandonment_pipeline(checkout, customer, reference_time=request.reference_time)

    response_fields = dict(
        checkout_id=result.checkout_id,
        abandonment=AbandonmentAssessmentResponse(
            checkout_id=result.abandonment.checkout_id,
            is_abandoned=result.abandonment.is_abandoned,
            abandonment_reason=result.abandonment.abandonment_reason,
            abandonment_age_minutes=result.abandonment.abandonment_age_minutes,
            amount_at_risk=result.abandonment.amount_at_risk,
            explanation=result.abandonment.explanation,
            evidence=result.abandonment.evidence,
        ),
    )
    if result.pipeline is not None:
        response_fields.update(_pipeline_result_to_fields(result.pipeline))
        # Phase 11 fix: this workflow's results were never being stored, so
        # analytics (and GET /recovery/{id}, and approval) silently missed
        # every checkout-abandonment case. Store the inner PipelineResult
        # under the synthetic transaction's ID, same as the failed-payment
        # workflow already does.
        _RECENT_RESULTS[result.pipeline.transaction_id] = result.pipeline
        _RECENT_CONTEXT[result.pipeline.transaction_id] = (result.transaction, customer)

    return CheckoutAbandonmentResponse(**response_fields)


# --- Phase 10 addition: human approval (approve/reject) ---

@router.post("/recovery/{transaction_id}/approve", response_model=RecoveryAnalyzeResponse)
def approve_or_reject(transaction_id: str, request: ApprovalRequest) -> RecoveryAnalyzeResponse:
    """
    Approve or reject a previously-escalated case. Calls ONLY
    apply_human_approval() — the actual approve/reject logic (constructing
    the human's PolicyDecision and re-running the unchanged Simulator) lives
    entirely in recoverx/approval/engine.py, not here.
    """
    result = _RECENT_RESULTS.get(transaction_id)
    context = _RECENT_CONTEXT.get(transaction_id)
    if result is None or context is None:
        raise HTTPException(
            status_code=404,
            detail=f"No analyzed case found for transaction_id={transaction_id!r} "
            f"(either it was never analyzed, or the server has restarted since).",
        )
    transaction, customer = context

    try:
        approval = HumanApprovalDecision(
            approver=request.approver, approved=request.approved, reason=request.reason
        )
        updated_result = apply_human_approval(result, transaction, customer, approval)
    except ValueError as exc:
        # Includes the "this case was not escalated" guard from the approval
        # engine — a 409 (Conflict), not a validation error, since the
        # request body itself may be perfectly well-formed.
        raise HTTPException(status_code=409, detail=str(exc))

    _RECENT_RESULTS[transaction_id] = updated_result
    return _to_response(updated_result)
