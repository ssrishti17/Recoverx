"""
Evaluation Engine.

Answers: "Across a batch of transactions, how much simulated revenue does
RecoverX recover compared to a naive baseline strategy?"

    Iterable[(Transaction, Customer)]
                |
            evaluate()
                |
        EvaluationReport

Baseline strategy, as specified: "always retry once" — no diagnosis-driven
action selection, no Policy Engine safety checks. This is deliberately naive
(that's the point of a baseline) but reuses the SAME deterministic outcome
mechanics as RecoverX's own RETRY_PAYMENT simulation (Phase 6's
_deterministic_payment_outcome, reached via the same simulate() function) —
so the comparison is fair: both strategies' "did the retry succeed" question
is answered by the identical deterministic rule, not two different ones.

Where retrying isn't even a coherent concept (CHECKOUT_ABANDONMENT — no
payment was ever attempted — or UNKNOWN root cause), baseline recovery is 0,
matching reality: you cannot retry a payment that was never made.

CRITICAL DISTINCTION, enforced throughout: every figure produced here is a
SIMULATED outcome (Phase 6), never a claim about real historical or business
revenue. Field names throughout this module and its API response use
"simulated_*" for exactly this reason — this report is a decision-support
comparison for demo/evaluation purposes, not a financial statement.
"""
from dataclasses import dataclass, field
from typing import Iterable

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.risk_engine.engine import assess_risk
from recoverx.diagnosis.engine import diagnose, DiagnosisResult
from recoverx.decision.engine import compare_all_candidates, DecisionResult, RETRY_PAYMENT
from recoverx.policy.engine import PolicyDecision, ALLOW
from recoverx.simulator.simulator import simulate, SimulationResult
from recoverx.api.pipeline import run_recovery_pipeline

# Distinguishes a baseline-strategy PolicyDecision from a real, safety-checked
# one in any audit trail — the baseline deliberately bypasses Policy (that's
# what makes it a naive baseline), and this reason string says so explicitly
# rather than silently pretending it passed real safety checks.
BASELINE_REASON = "Baseline strategy: always retry once, no policy safety checks applied."


def run_baseline_retry(
    transaction: Transaction,
    customer: Customer | None,
    diagnosis: DiagnosisResult,
) -> SimulationResult:
    """
    Simulate the naive "always retry once" baseline for a single transaction.
    Reuses compare_all_candidates() (Phase 12) to get RETRY_PAYMENT's
    estimated probability for this root cause, and the real simulate()
    (Phase 6) for the deterministic outcome — no new probability or outcome
    logic is introduced here.
    """
    if transaction.status == "success":
        return simulate(
            PolicyDecision(
                transaction_id=transaction.transaction_id, decision=ALLOW,
                requested_action="NO_ACTION", final_action="NO_ACTION", allowed=True,
                policy_reasons=["Baseline: transaction already succeeded; nothing to retry."],
            ),
            transaction, customer, None,
        )

    candidates = {c.action: c for c in compare_all_candidates(transaction, diagnosis, customer)}
    retry_candidate = candidates.get(RETRY_PAYMENT)

    if retry_candidate is None:
        # No coherent retry exists for this root cause (e.g. checkout
        # abandonment — no payment was ever attempted). Baseline recovers
        # nothing, honestly, rather than forcing a retry that makes no sense.
        return simulate(
            PolicyDecision(
                transaction_id=transaction.transaction_id, decision=ALLOW,
                requested_action="DO_NOT_CONTACT", final_action="DO_NOT_CONTACT", allowed=True,
                policy_reasons=["Baseline: no payment was ever attempted; nothing to retry."],
            ),
            transaction, customer, None,
        )

    baseline_decision = DecisionResult(
        transaction_id=transaction.transaction_id,
        recommended_action=RETRY_PAYMENT,
        recovery_probability=retry_candidate.recovery_probability,
        expected_recovery=retry_candidate.expected_recovery,
        intervention_cost=retry_candidate.intervention_cost,
        expected_net_recovery=retry_candidate.expected_net_recovery,
        confidence=1.0,  # baseline has no notion of decision confidence
        reason=BASELINE_REASON,
        alternatives=[],
    )
    naive_policy = PolicyDecision(
        transaction_id=transaction.transaction_id, decision=ALLOW,
        requested_action=RETRY_PAYMENT, final_action=RETRY_PAYMENT, allowed=True,
        policy_reasons=[BASELINE_REASON],
    )
    return simulate(naive_policy, transaction, customer, baseline_decision)


@dataclass
class PolicyDecisionBucket:
    count: int = 0
    revenue_at_risk: float = 0.0
    simulated_recovery: float = 0.0


@dataclass
class EvaluationReport:
    total_cases: int = 0
    total_revenue_at_risk: float = 0.0
    baseline_total_recovered: float = 0.0
    baseline_total_cost: float = 0.0
    baseline_net_recovered: float = 0.0
    recoverx_total_recovered: float = 0.0
    recoverx_total_cost: float = 0.0
    recoverx_net_recovered: float = 0.0
    # (recoverx_net - baseline_net) / baseline_net, as a fraction. None when
    # baseline recovered nothing at all (division would be meaningless, not
    # just zero — there's no percentage improvement over a zero baseline).
    improvement_fraction: float | None = None
    # IMPORTANT, read before interpreting improvement_fraction: only
    # RETRY_PAYMENT/WAIT_AND_RETRY simulate a nonzero recovery outcome (see
    # Phase 6) — sending a payment link/reminder/incentive doesn't fabricate
    # a guess about whether the customer subsequently pays. This breakdown
    # shows how much revenue sits in each RecoverX policy outcome, so a
    # lower recoverx_net_recovered than baseline is visible as "money
    # correctly deferred to escalation/policy, not lost" rather than a
    # silent, misleading gap. A naive always-retry baseline gets simulated
    # credit for blindly retrying cases RecoverX correctly escalates or
    # blocks (high-value, retry-limit-exhausted) — this is the safety
    # tradeoff working as intended, not a defect in RecoverX.
    recoverx_by_policy_decision: dict[str, PolicyDecisionBucket] = field(default_factory=dict)


def evaluate(cases: Iterable[tuple[Transaction, Customer | None]]) -> EvaluationReport:
    """
    Run both the baseline strategy and the full RecoverX pipeline over every
    (transaction, customer) pair and report aggregate SIMULATED totals for
    each, plus the improvement of RecoverX's net recovery over baseline's.
    """
    report = EvaluationReport()

    for transaction, customer in cases:
        report.total_cases += 1

        risk = assess_risk(transaction, customer)
        report.total_revenue_at_risk += risk.revenue_at_risk

        diagnosis = diagnose(transaction, customer, risk)
        baseline_result = run_baseline_retry(transaction, customer, diagnosis)
        report.baseline_total_recovered += baseline_result.simulated_recovery_amount
        report.baseline_total_cost += baseline_result.simulated_cost

        recoverx_result = run_recovery_pipeline(transaction, customer)
        report.recoverx_total_recovered += recoverx_result.simulation.simulated_recovery_amount
        report.recoverx_total_cost += recoverx_result.simulation.simulated_cost

        bucket_key = recoverx_result.policy.decision
        bucket = report.recoverx_by_policy_decision.setdefault(bucket_key, PolicyDecisionBucket())
        bucket.count += 1
        bucket.revenue_at_risk += risk.revenue_at_risk
        bucket.simulated_recovery += recoverx_result.simulation.simulated_recovery_amount

    report.total_revenue_at_risk = round(report.total_revenue_at_risk, 2)
    report.baseline_total_recovered = round(report.baseline_total_recovered, 2)
    report.baseline_total_cost = round(report.baseline_total_cost, 2)
    report.baseline_net_recovered = round(report.baseline_total_recovered - report.baseline_total_cost, 2)
    report.recoverx_total_recovered = round(report.recoverx_total_recovered, 2)
    report.recoverx_total_cost = round(report.recoverx_total_cost, 2)
    report.recoverx_net_recovered = round(report.recoverx_total_recovered - report.recoverx_total_cost, 2)

    if report.baseline_net_recovered > 0:
        report.improvement_fraction = round(
            (report.recoverx_net_recovered - report.baseline_net_recovered) / report.baseline_net_recovered, 4
        )

    for bucket in report.recoverx_by_policy_decision.values():
        bucket.revenue_at_risk = round(bucket.revenue_at_risk, 2)
        bucket.simulated_recovery = round(bucket.simulated_recovery, 2)

    return report
