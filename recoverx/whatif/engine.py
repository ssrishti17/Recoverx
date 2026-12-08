"""
What-If Strategy Simulator.

Answers: "For this transaction, what would each plausible recovery strategy
look like — economically AND from a policy standpoint — if we chose it?"

    Transaction + Customer
            |
    compare_strategies()
            |
    list[WhatIfOption]  (one per candidate action, ranked by expected net recovery)

This is READ-ONLY and HYPOTHETICAL. It never calls the Simulator (Phase 6)
and never executes anything — there is nothing here that resembles an
Action Executor. It only asks two already-existing questions for every
plausible action: "what would the economics be?" (Decision Engine) and
"would Policy actually allow it?" (Policy Engine) — without committing to
any one of them. Nothing here mutates the Transaction/Customer/DiagnosisResult
it's given.

No new business logic: this module is a thin composition of Risk, Diagnosis,
Decision (via the Phase 12 compare_all_candidates() addition), and Policy —
every rule, threshold, and probability estimate still lives exactly where it
always has.
"""
from dataclasses import dataclass, field
from typing import Optional

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.risk_engine.engine import assess_risk
from recoverx.diagnosis.engine import diagnose, NO_ACTIVE_FAILURE
from recoverx.decision.engine import compare_all_candidates, DecisionResult
from recoverx.policy.engine import evaluate_policy


@dataclass
class WhatIfOption:
    action: str
    recovery_probability: float
    expected_recovery: float
    intervention_cost: float
    expected_net_recovery: float
    policy_decision: str  # ALLOW | BLOCK | MODIFY | ESCALATE
    policy_allowed: bool
    policy_final_action: str
    policy_reasons: list[str] = field(default_factory=list)


def compare_strategies(transaction: Transaction, customer: Optional[Customer] = None) -> list[WhatIfOption]:
    """
    Compare every recovery strategy plausible for this transaction's
    diagnosed root cause, ranked by expected net recovery, each annotated
    with whether the Policy Engine would actually allow it.

    Returns an empty list if there is nothing to compare (the transaction
    already succeeded — no active recovery opportunity exists to strategize
    about).
    """
    risk = assess_risk(transaction, customer)
    diagnosis = diagnose(transaction, customer, risk)

    if diagnosis.root_cause == NO_ACTIVE_FAILURE:
        return []

    candidates = compare_all_candidates(transaction, diagnosis, customer)

    options: list[WhatIfOption] = []
    for candidate in candidates:
        # A synthetic DecisionResult representing "if we chose this specific
        # action" — never returned or stored anywhere as if it were the real
        # recommendation; it exists only to let evaluate_policy() judge this
        # one hypothetical choice. confidence uses the diagnosis's own
        # confidence (a documented simplification — see module docstring):
        # the full decision-confidence formula factors in the margin between
        # the top two ranked candidates, which isn't a meaningful question to
        # ask separately for each option in a side-by-side comparison.
        hypothetical_decision = DecisionResult(
            transaction_id=transaction.transaction_id,
            recommended_action=candidate.action,
            recovery_probability=candidate.recovery_probability,
            expected_recovery=candidate.expected_recovery,
            intervention_cost=candidate.intervention_cost,
            expected_net_recovery=candidate.expected_net_recovery,
            confidence=diagnosis.confidence,
            reason="What-if comparison — not necessarily the recommended action.",
            alternatives=[],
        )
        policy = evaluate_policy(transaction, hypothetical_decision, customer, diagnosis, risk)

        options.append(
            WhatIfOption(
                action=candidate.action,
                recovery_probability=candidate.recovery_probability,
                expected_recovery=candidate.expected_recovery,
                intervention_cost=candidate.intervention_cost,
                expected_net_recovery=candidate.expected_net_recovery,
                policy_decision=policy.decision,
                policy_allowed=policy.allowed,
                policy_final_action=policy.final_action,
                policy_reasons=policy.policy_reasons,
            )
        )

    return options
