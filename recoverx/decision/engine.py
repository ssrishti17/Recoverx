"""
Recovery Decision Engine.

Answers: "Given the diagnosed cause, what recovery action has the highest
expected value and is appropriate here?" — a RECOMMENDATION only.

    Transaction + Customer + RiskAssessment + DiagnosisResult
                        |
                  Decision Engine
                        |
                  DecisionResult

Architecture boundary (do not blur this):
  Phase 3 (Diagnosis) answers "what is wrong?"
  Phase 4 (this module) answers "what should we try?"
  Phase 5 (Policy Engine, not built yet) will answer "are we allowed to do it?"

This module MUST NOT:
  - execute any action (no Action Executor call exists here)
  - contain an authorization/approval field (that belongs to Phase 5 — a
    DecisionResult is a recommendation, not a permission slip)
  - import sqlite3 or recoverx.database

recovery_probability vs. risk_score: these are different questions.
risk_score (Phase 2) = "how significant is the money at stake?"
recovery_probability (this module) = "how likely is THIS SPECIFIC ACTION to
get that money back?" It is never derived by dividing risk_score by 100.

All probabilities, costs, and confidence values below are transparent,
rule-based estimates for decision simulation — not statistically trained
predictions and not real payment-provider costs. Phase 9 may later replace
the probability estimation with a trained ML model behind this same interface.
"""
from dataclasses import dataclass, field
from typing import Optional

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.risk_engine.engine import RiskAssessment
from recoverx.diagnosis.engine import (
    DiagnosisResult,
    NO_ACTIVE_FAILURE,
    TEMPORARY_PAYMENT_FAILURE,
    BANK_UNAVAILABLE,
    EXPIRED_PAYMENT_METHOD,
    INSUFFICIENT_FUNDS,
    INVALID_PAYMENT_DETAILS,
    CHECKOUT_ABANDONMENT,
    UNKNOWN,
)

# ---------------------------------------------------------------------------
# Action catalogue. The Decision Engine may only ever recommend one of these.
# ---------------------------------------------------------------------------
RETRY_PAYMENT = "RETRY_PAYMENT"
WAIT_AND_RETRY = "WAIT_AND_RETRY"
SEND_PAYMENT_LINK = "SEND_PAYMENT_LINK"
SEND_REMINDER = "SEND_REMINDER"
OFFER_LIMITED_INCENTIVE = "OFFER_LIMITED_INCENTIVE"
ESCALATE_TO_HUMAN = "ESCALATE_TO_HUMAN"
DO_NOT_CONTACT = "DO_NOT_CONTACT"
# Terminal result for transactions with nothing left to recover — deliberately
# NOT in the "real" action catalogue above; it is never a competitive candidate,
# only a special early-exit result (see decide()).
NO_ACTION = "NO_ACTION"

ALL_ACTIONS = {
    RETRY_PAYMENT,
    WAIT_AND_RETRY,
    SEND_PAYMENT_LINK,
    SEND_REMINDER,
    OFFER_LIMITED_INCENTIVE,
    ESCALATE_TO_HUMAN,
    DO_NOT_CONTACT,
    NO_ACTION,
}

# ---------------------------------------------------------------------------
# Intervention cost estimates (simulation-only, in the same currency unit as
# transaction.amount — i.e. INR). These represent rough operational cost
# (SMS/email infra, human time, incentive value) for demo purposes, NOT real
# payment-provider or SMS-gateway pricing.
# ---------------------------------------------------------------------------
FIXED_INTERVENTION_COSTS: dict[str, float] = {
    RETRY_PAYMENT: 5.0,
    WAIT_AND_RETRY: 5.0,
    SEND_PAYMENT_LINK: 15.0,
    SEND_REMINDER: 10.0,
    ESCALATE_TO_HUMAN: 150.0,  # human operator time
    DO_NOT_CONTACT: 0.0,
    NO_ACTION: 0.0,
}
# OFFER_LIMITED_INCENTIVE's cost is not fixed — it's a percentage of the
# transaction amount (the discount/cashback offered), computed at decision time.
INCENTIVE_PERCENT_OF_AMOUNT = 0.05  # 5% — a documented default, not a policy cap

# ---------------------------------------------------------------------------
# Recovery probability: base success rate per (root_cause, action) pair.
# These are the actions considered plausible for each root cause. A root
# cause not listed here (there isn't one currently) would fall back to the
# UNKNOWN row.
# ---------------------------------------------------------------------------
CANDIDATE_ACTIONS_BY_ROOT_CAUSE: dict[str, dict[str, float]] = {
    TEMPORARY_PAYMENT_FAILURE: {
        RETRY_PAYMENT: 0.75,
        WAIT_AND_RETRY: 0.70,
        SEND_PAYMENT_LINK: 0.55,
        ESCALATE_TO_HUMAN: 0.40,
    },
    BANK_UNAVAILABLE: {
        WAIT_AND_RETRY: 0.65,
        RETRY_PAYMENT: 0.50,
        SEND_PAYMENT_LINK: 0.45,
        ESCALATE_TO_HUMAN: 0.40,
    },
    EXPIRED_PAYMENT_METHOD: {
        SEND_PAYMENT_LINK: 0.70,
        SEND_REMINDER: 0.40,
        RETRY_PAYMENT: 0.10,
        ESCALATE_TO_HUMAN: 0.40,
    },
    INSUFFICIENT_FUNDS: {
        WAIT_AND_RETRY: 0.55,
        SEND_PAYMENT_LINK: 0.45,
        OFFER_LIMITED_INCENTIVE: 0.60,
        ESCALATE_TO_HUMAN: 0.40,
    },
    INVALID_PAYMENT_DETAILS: {
        SEND_PAYMENT_LINK: 0.65,
        SEND_REMINDER: 0.35,
        RETRY_PAYMENT: 0.15,
        ESCALATE_TO_HUMAN: 0.40,
    },
    CHECKOUT_ABANDONMENT: {
        SEND_REMINDER: 0.50,
        SEND_PAYMENT_LINK: 0.55,
        OFFER_LIMITED_INCENTIVE: 0.65,
        ESCALATE_TO_HUMAN: 0.40,
    },
    UNKNOWN: {
        ESCALATE_TO_HUMAN: 0.40,
        SEND_REMINDER: 0.30,
        WAIT_AND_RETRY: 0.25,
    },
}

# Actions whose probability is adjusted by retry_count (only these two
# literally repeat the same payment attempt).
RETRY_SENSITIVE_ACTIONS = {RETRY_PAYMENT, WAIT_AND_RETRY}
RETRY_PROBABILITY_DECAY_PER_ATTEMPT = 0.12
RETRY_PROBABILITY_FLOOR = 0.05

# Beyond this many prior retries, blindly retrying again is no longer offered
# as a candidate at all for the two "repeat the same payment" actions — this
# is what keeps the engine from ever recommending unlimited retries, per the
# "optimize expected net recovery, not retry count" principle.
MAX_BLIND_RETRY_ATTEMPTS = 3

# Actions whose probability benefits/suffers from customer payment history.
# Escalation/contact-suppression actions are deliberately excluded — a human
# operator's success isn't estimated from the customer's payment history here.
HISTORY_SENSITIVE_ACTIONS = {
    RETRY_PAYMENT,
    WAIT_AND_RETRY,
    SEND_PAYMENT_LINK,
    SEND_REMINDER,
    OFFER_LIMITED_INCENTIVE,
}
HISTORY_MIN_SAMPLE_SIZE = 3
STRONG_HISTORY_FAILURE_RATE = 0.2
WEAK_HISTORY_FAILURE_RATE = 0.6
STRONG_HISTORY_BONUS = 0.08
WEAK_HISTORY_PENALTY = 0.08

# If diagnosis confidence falls below this, the engine escalates to a human
# rather than trust an EV calculation built on a shaky diagnosis.
LOW_DIAGNOSIS_CONFIDENCE_THRESHOLD = 0.5

MAX_ALTERNATIVES_SHOWN = 3


@dataclass
class ActionEstimate:
    """One candidate action's estimated economics — used both as the chosen
    recommendation and as an entry in `alternatives`."""
    action: str
    recovery_probability: float
    expected_recovery: float
    intervention_cost: float
    expected_net_recovery: float


@dataclass
class DecisionResult:
    transaction_id: str
    recommended_action: str
    recovery_probability: float
    expected_recovery: float
    intervention_cost: float
    expected_net_recovery: float
    confidence: float
    reason: str
    alternatives: list[ActionEstimate] = field(default_factory=list)
    # Deliberately NO "approved" / "authorized" field anywhere on this class.
    # See module docstring: authorization is Phase 5's responsibility, not this one.


def _clip(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _incentive_cost(amount: float) -> float:
    return round(amount * INCENTIVE_PERCENT_OF_AMOUNT, 2)


def _intervention_cost(action: str, amount: float) -> float:
    if action == OFFER_LIMITED_INCENTIVE:
        return _incentive_cost(amount)
    return FIXED_INTERVENTION_COSTS[action]


def _estimate_probability(
    action: str,
    base_probability: float,
    transaction: Transaction,
    customer: Optional[Customer],
) -> float:
    probability = base_probability

    if action in RETRY_SENSITIVE_ACTIONS and transaction.retry_count > 0:
        probability -= transaction.retry_count * RETRY_PROBABILITY_DECAY_PER_ATTEMPT
        probability = max(probability, RETRY_PROBABILITY_FLOOR)

    if action in HISTORY_SENSITIVE_ACTIONS and customer is not None:
        total = customer.previous_successes + customer.previous_failures
        if total >= HISTORY_MIN_SAMPLE_SIZE:
            failure_rate = customer.previous_failures / total
            if failure_rate <= STRONG_HISTORY_FAILURE_RATE:
                probability += STRONG_HISTORY_BONUS
            elif failure_rate >= WEAK_HISTORY_FAILURE_RATE:
                probability -= WEAK_HISTORY_PENALTY

    return round(_clip(probability), 2)


def _build_estimate(
    action: str,
    base_probability: float,
    transaction: Transaction,
    customer: Optional[Customer],
) -> ActionEstimate:
    probability = _estimate_probability(action, base_probability, transaction, customer)
    expected_recovery = round(transaction.amount * probability, 2)
    cost = _intervention_cost(action, transaction.amount)
    net = round(expected_recovery - cost, 2)
    return ActionEstimate(
        action=action,
        recovery_probability=probability,
        expected_recovery=expected_recovery,
        intervention_cost=cost,
        expected_net_recovery=net,
    )


def _candidate_actions(root_cause: str, transaction: Transaction) -> dict[str, float]:
    base = dict(CANDIDATE_ACTIONS_BY_ROOT_CAUSE.get(root_cause, CANDIDATE_ACTIONS_BY_ROOT_CAUSE[UNKNOWN]))
    if transaction.retry_count >= MAX_BLIND_RETRY_ATTEMPTS:
        base.pop(RETRY_PAYMENT, None)
    return base


def compare_all_candidates(
    transaction: Transaction,
    diagnosis: DiagnosisResult,
    customer: Optional[Customer] = None,
) -> list[ActionEstimate]:
    """
    Phase 12 (What-If Simulator) support: returns EVERY candidate action's
    estimated economics for this transaction's diagnosed root cause, ranked
    by expected net recovery — not just the top pick plus top-3 alternatives
    that decide() returns.

    Reuses exactly the same candidate-building (_candidate_actions) and
    estimation (_build_estimate) logic decide() itself uses. Adds no new
    rules, thresholds, or probability adjustments — this is a read-only view
    into the same computation, never a second decision-making path.
    """
    candidates = _candidate_actions(diagnosis.root_cause, transaction)
    estimates = [
        _build_estimate(action, base_prob, transaction, customer)
        for action, base_prob in candidates.items()
    ]
    return sorted(estimates, key=lambda e: e.expected_net_recovery, reverse=True)


def _decision_confidence(
    diagnosis: DiagnosisResult,
    primary: ActionEstimate,
    ranked: list[ActionEstimate],
) -> float:
    """
    Rule-based decision confidence — NOT an ML confidence score. Reflects:
      - how confident the underlying diagnosis was
      - how clearly the primary action beats the next-best alternative
        (a razor-thin margin between two options means we're less sure this
        specific one is "the" right call, even if the diagnosis was solid)
    """
    if len(ranked) <= 1:
        margin_factor = 1.0
    else:
        second_best = ranked[1]
        gap = primary.expected_net_recovery - second_best.expected_net_recovery
        # Scaled against a fixed reference band rather than the primary value
        # itself, so a small transaction doesn't automatically read as "low margin".
        margin_factor = _clip(gap / 200.0)
    return round(_clip(0.5 * diagnosis.confidence + 0.5 * margin_factor), 2)


def decide(
    transaction: Transaction,
    diagnosis: DiagnosisResult,
    customer: Optional[Customer] = None,
    risk_assessment: Optional[RiskAssessment] = None,
) -> DecisionResult:
    """
    Recommend the recovery action with the highest expected net recovery,
    subject to a small number of safety-motivated overrides (already-succeeded,
    opted-out, low-confidence diagnosis). This function never executes
    anything and never sets an authorization/approval flag — see module docstring.
    """
    # --- Terminal case: nothing to recover ---
    if diagnosis.root_cause == NO_ACTIVE_FAILURE:
        return DecisionResult(
            transaction_id=transaction.transaction_id,
            recommended_action=NO_ACTION,
            recovery_probability=0.0,
            expected_recovery=0.0,
            intervention_cost=0.0,
            expected_net_recovery=0.0,
            confidence=1.0,
            reason="Transaction already succeeded; there is nothing to recover.",
            alternatives=[],
        )

    # --- Opted-out customer: never recommend contact, regardless of EV ---
    if customer is not None and customer.opted_out:
        return DecisionResult(
            transaction_id=transaction.transaction_id,
            recommended_action=DO_NOT_CONTACT,
            recovery_probability=0.0,
            expected_recovery=0.0,
            intervention_cost=0.0,
            expected_net_recovery=0.0,
            confidence=1.0,
            reason="Customer has opted out of contact; no recovery action will be recommended.",
            alternatives=[],
        )

    # --- Build and rank every plausible candidate for this root cause ---
    candidates = _candidate_actions(diagnosis.root_cause, transaction)
    estimates = [
        _build_estimate(action, base_prob, transaction, customer)
        for action, base_prob in candidates.items()
    ]
    ranked = sorted(estimates, key=lambda e: e.expected_net_recovery, reverse=True)

    # --- Low-confidence diagnosis: escalate rather than trust the EV ranking ---
    if diagnosis.confidence < LOW_DIAGNOSIS_CONFIDENCE_THRESHOLD:
        escalate_estimate = next(
            (e for e in ranked if e.action == ESCALATE_TO_HUMAN),
            _build_estimate(ESCALATE_TO_HUMAN, CANDIDATE_ACTIONS_BY_ROOT_CAUSE[UNKNOWN][ESCALATE_TO_HUMAN], transaction, customer),
        )
        alternatives = [e for e in ranked if e.action != ESCALATE_TO_HUMAN][:MAX_ALTERNATIVES_SHOWN]
        return DecisionResult(
            transaction_id=transaction.transaction_id,
            recommended_action=ESCALATE_TO_HUMAN,
            recovery_probability=escalate_estimate.recovery_probability,
            expected_recovery=escalate_estimate.expected_recovery,
            intervention_cost=escalate_estimate.intervention_cost,
            expected_net_recovery=escalate_estimate.expected_net_recovery,
            confidence=round(_clip(diagnosis.confidence), 2),
            reason=(
                f"Diagnosis confidence ({diagnosis.confidence}) is below the "
                f"{LOW_DIAGNOSIS_CONFIDENCE_THRESHOLD} threshold for automated action; "
                f"escalating to a human reviewer instead of acting on an uncertain diagnosis."
            ),
            alternatives=alternatives,
        )

    # --- Normal case: pick the highest expected-net-recovery candidate ---
    primary = ranked[0]
    alternatives = ranked[1:MAX_ALTERNATIVES_SHOWN + 1]
    confidence = _decision_confidence(diagnosis, primary, ranked)

    if alternatives:
        alt_summary = ", ".join(f"{a.action} (₹{a.expected_net_recovery:,.0f} net)" for a in alternatives)
        reason = (
            f"{primary.action} has the highest expected net recovery "
            f"(₹{primary.expected_net_recovery:,.0f}) among the options considered for "
            f"root cause {diagnosis.root_cause}: {alt_summary}."
        )
    else:
        reason = (
            f"{primary.action} was the only action considered appropriate for root cause "
            f"{diagnosis.root_cause}, with an expected net recovery of ₹{primary.expected_net_recovery:,.0f}."
        )

    return DecisionResult(
        transaction_id=transaction.transaction_id,
        recommended_action=primary.action,
        recovery_probability=primary.recovery_probability,
        expected_recovery=primary.expected_recovery,
        intervention_cost=primary.intervention_cost,
        expected_net_recovery=primary.expected_net_recovery,
        confidence=confidence,
        reason=reason,
        alternatives=alternatives,
    )
