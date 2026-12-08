"""
End-to-end pipeline orchestrator.

This is the ONE place that wires the verified engines together in order.
It contains NO business logic of its own — it only calls, in sequence:

    Risk Engine -> Diagnosis Engine -> Decision Engine -> Policy Engine -> Simulator

and packages their results. The engines never call each other directly; this
function is the only orchestrator. The API layer (Phase 7's FastAPI app) is a
thin wrapper that calls this function and serializes its result — it must
never recompute risk, diagnosis, decision, or policy itself.

Deliberately has NO dependency on FastAPI, Pydantic, or any web framework, so
it can be built, run, and tested without those packages being installed.

--- Phase 8 addition: checkout abandonment ---

run_checkout_abandonment_pipeline() supports Workflow B (checkout abandonment)
using the SAME five engines as Workflow A (failed-payment recovery, above) —
no second pipeline, no duplicated Risk/Diagnosis/Decision/Policy/Simulator
logic. It works by:

  1. Running the (new, Phase 8) deterministic abandonment detector.
  2. If genuinely abandoned, synthesizing a Transaction from the
     CheckoutSession (status="failed", failure_reason="customer_abandoned" —
     a failure_reason the Diagnosis Engine already maps to CHECKOUT_ABANDONMENT,
     so no Diagnosis Engine change was needed).
  3. Calling run_recovery_pipeline() on that synthetic transaction — the exact
     same function Workflow A uses, completely unchanged.

If the checkout is not actually abandoned (still active, already completed,
or a payment was attempted and failed — which belongs to Workflow A instead),
none of the five engines run at all: there is nothing to recover.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.risk_engine.engine import assess_risk, RiskAssessment
from recoverx.diagnosis.engine import diagnose, DiagnosisResult
from recoverx.decision.engine import decide, DecisionResult
from recoverx.policy.engine import evaluate_policy, PolicyDecision
from recoverx.simulator.simulator import simulate, SimulationResult
from recoverx.checkout.models import CheckoutSession
from recoverx.checkout.detection import detect_abandonment, AbandonmentAssessment


@dataclass
class PipelineResult:
    transaction_id: str
    risk: RiskAssessment
    diagnosis: DiagnosisResult
    decision: DecisionResult
    policy: PolicyDecision
    simulation: SimulationResult


def run_recovery_pipeline(
    transaction: Transaction,
    customer: Optional[Customer] = None,
) -> PipelineResult:
    """
    Run the full, verified RecoverX pipeline for one transaction and return
    every stage's result. This is the only function the API layer is allowed
    to call to get a recovery outcome — the API must never call
    assess_risk/diagnose/decide/evaluate_policy/simulate directly, and must
    never call the Simulator with anything other than the PolicyDecision this
    function produces.
    """
    risk = assess_risk(transaction, customer)
    diagnosis = diagnose(transaction, customer, risk)
    decision = decide(transaction, diagnosis, customer, risk)
    policy = evaluate_policy(transaction, decision, customer, diagnosis, risk)
    simulation = simulate(policy, transaction, customer, decision)

    return PipelineResult(
        transaction_id=transaction.transaction_id,
        risk=risk,
        diagnosis=diagnosis,
        decision=decision,
        policy=policy,
        simulation=simulation,
    )


@dataclass
class CheckoutPipelineResult:
    checkout_id: str
    abandonment: AbandonmentAssessment
    # None when the checkout is not an active recovery opportunity (still
    # active, already completed, or a failed payment attempt belonging to
    # the other workflow) — no engine call was made, because there is
    # nothing to recover.
    pipeline: Optional[PipelineResult] = None
    # Phase 11 addition: the synthetic Transaction built for the pipeline run
    # (None whenever `pipeline` is None, for the same reason). Exposed so
    # API-layer code can store it as approval/retrieval context — previously
    # this was built internally and discarded, which meant checkout-
    # abandonment cases were invisible to analytics, retrieval, and approval.
    transaction: Optional[Transaction] = None


def run_checkout_abandonment_pipeline(
    checkout: CheckoutSession,
    customer: Optional[Customer] = None,
    reference_time: Optional[datetime] = None,
) -> CheckoutPipelineResult:
    """
    Run the checkout-abandonment workflow for one checkout session.

    `reference_time` defaults to the current UTC time if not given (the only
    place wall-clock time enters this workflow) — pass it explicitly for
    deterministic/testable behavior, which every test in this project does.
    """
    if reference_time is None:
        reference_time = datetime.now(timezone.utc)

    assessment = detect_abandonment(checkout, reference_time)

    if not assessment.is_abandoned:
        return CheckoutPipelineResult(checkout_id=checkout.checkout_id, abandonment=assessment, pipeline=None)

    synthetic_transaction = Transaction(
        transaction_id=checkout.transaction_id or checkout.checkout_id,
        customer_id=checkout.customer_id,
        amount=checkout.amount,
        currency=checkout.currency,
        payment_method="unknown",  # no payment was ever attempted — see Transaction model docstring
        status="failed",
        failure_reason="customer_abandoned",  # already maps to CHECKOUT_ABANDONMENT in the Diagnosis Engine
        retry_count=checkout.previous_recovery_attempts,  # reused by Policy's MAX_CONTACT_ATTEMPTS rule
        is_simulated=True,
    )

    pipeline_result = run_recovery_pipeline(synthetic_transaction, customer)

    return CheckoutPipelineResult(
        checkout_id=checkout.checkout_id,
        abandonment=assessment,
        pipeline=pipeline_result,
        transaction=synthetic_transaction,
    )

