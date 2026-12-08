"""
Batch Revenue Recovery Evaluation — AI Agent pipeline (Phase 15, Part 6).

Answers: "Across a batch of transactions, run through the FULL Phase 15
pipeline (AI Agent + Guardrails, not just the Phase 6-14 pipeline), what
actually happens?" — using the SAME synthetic dataset generator introduced
in Phase 13 (`recoverx.dataset.generator`, completely unmodified) and the
SAME deterministic Simulator (Phase 6, unmodified).

    Iterable[(Transaction, Customer)]
                |
            evaluate_agent()
                |
        AgentEvaluationReport

CRITICAL, non-negotiable: every field below is computed by ACTUALLY RUNNING
`run_agent_recovery_pipeline()` over the given cases — never invented, never
hardcoded. See `recoverx/api/routes/agent.py`'s evaluation route for how this
is exposed, and the Phase 15 README section for the real numbers this
produces on the standard 5,000-case dataset.

WHY THIS MODULE DOES NOT REPORT PRECISION / RECALL / F1 / ROC-AUC:
those metrics require a ground-truth label ("this case genuinely should
have been recovered") to compare predictions against. Phase 13's dataset
generator explicitly and deliberately does NOT fabricate such a label (see
its module docstring: "this generator does NOT decide whether any
transaction 'would have been recovered'... inventing a ground truth the
pipeline is then graded against... this project's anti-hallucination
principle rules out"). Computing a classification metric against a label
that does not exist would mean inventing one — exactly what Phase 13, and
this project's guiding principle throughout, refuses to do. Every metric
below is instead a real, directly observable aggregate of the deterministic
simulation's own actual behavior (counts and sums), which the methodology
genuinely supports.
"""
from dataclasses import dataclass
from typing import Iterable, Optional

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.simulator.simulator import RECOVERY_ATTEMPT_ACTIONS
from recoverx.guardrails.models import MerchantRecoveryPolicy, DEFAULT_MERCHANT_POLICY
from recoverx.api.agent_pipeline import run_agent_recovery_pipeline


@dataclass
class AgentEvaluationReport:
    total_cases: int = 0
    total_revenue_at_risk: float = 0.0
    eligible_cases: int = 0
    recovery_attempts: int = 0
    successful_recoveries: int = 0
    # Fraction of ATTEMPTS that succeeded. None when there were zero attempts
    # (a percentage of zero attempts is not a meaningful number, not just 0).
    recovery_rate: Optional[float] = None
    revenue_recovered: float = 0.0
    # Fraction of at-risk revenue actually recovered. 0.0 when there was no
    # revenue at risk to begin with (avoids a division-by-zero reading as
    # 100% or crashing).
    revenue_recovery_percentage: float = 0.0
    blocked_actions: int = 0
    customer_opt_outs: int = 0
    stopped_cases: int = 0
    # Average simulated recovery amount PER SUCCESSFUL RECOVERY (not per
    # case) — 0.0 when there were no successful recoveries.
    average_recovery_value: float = 0.0


def evaluate_agent(
    cases: Iterable[tuple[Transaction, Customer | None]],
    merchant_policy: MerchantRecoveryPolicy = DEFAULT_MERCHANT_POLICY,
) -> AgentEvaluationReport:
    """
    Run the full Phase 15 AI-agent-enhanced pipeline over every
    (transaction, customer) pair and report real, actually-computed
    aggregate metrics. Never mutates any input case.
    """
    report = AgentEvaluationReport()

    for transaction, customer in cases:
        report.total_cases += 1
        result = run_agent_recovery_pipeline(transaction, customer, merchant_policy)

        report.total_revenue_at_risk += result.risk.revenue_at_risk

        if result.diagnosis.eligible_for_recovery:
            report.eligible_cases += 1

        if customer is not None and customer.opted_out:
            report.customer_opt_outs += 1

        if result.guardrails.stopped:
            report.stopped_cases += 1

        if result.guardrails.final_action == "DO_NOT_CONTACT":
            report.blocked_actions += 1

        if result.guardrails.allowed and result.guardrails.final_action in RECOVERY_ATTEMPT_ACTIONS:
            report.recovery_attempts += 1
            if result.simulation.success and result.simulation.simulated_recovery_amount > 0:
                report.successful_recoveries += 1

        report.revenue_recovered += result.simulation.simulated_recovery_amount

    report.total_revenue_at_risk = round(report.total_revenue_at_risk, 2)
    report.revenue_recovered = round(report.revenue_recovered, 2)

    if report.recovery_attempts > 0:
        report.recovery_rate = round(report.successful_recoveries / report.recovery_attempts, 4)
    if report.total_revenue_at_risk > 0:
        report.revenue_recovery_percentage = round(
            report.revenue_recovered / report.total_revenue_at_risk, 4
        )
    if report.successful_recoveries > 0:
        report.average_recovery_value = round(
            report.revenue_recovered / report.successful_recoveries, 2
        )

    return report
