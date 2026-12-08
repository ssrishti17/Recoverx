"""
Revenue Risk Engine.

Answers: "How much revenue is currently at risk, and how urgent is the
recovery opportunity?" — for a single Transaction (+ optional Customer context).

Design principles (all deliberate, see README for the full writeup):
  - Deterministic: same input -> same output, always. No randomness anywhere.
  - Explainable: every point on the score maps to a human-readable reason,
    generated only from data actually present on the input objects.
  - Decoupled from storage: takes plain Transaction/Customer model objects,
    never touches the database. Callers fetch the objects however they like.
  - Fails safe: invalid/missing data degrades to a conservative, documented
    default rather than crashing or fabricating a confident answer.
"""
from dataclasses import dataclass, field
from typing import Optional

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction

# ---------------------------------------------------------------------------
# Scoring constants. All weights sum to 100 (the max possible risk_score).
# Change these here, not inline in the scoring function, so the methodology
# stays in one documented place.
# ---------------------------------------------------------------------------

AMOUNT_WEIGHT = 55.0
AMOUNT_REFERENCE = 50_000.0  # amount at/above this earns the full AMOUNT_WEIGHT

FAILURE_REASON_WEIGHT = 20.0
# Points out of FAILURE_REASON_WEIGHT for each known failure reason.
# Lower points = more likely a quick, low-friction fix (e.g. a typo);
# higher points = more likely to need a stronger intervention or may not
# be recoverable at all.
FAILURE_REASON_POINTS: dict[str, float] = {
    "temporary_bank_failure": 10.0,
    "bank_unavailable": 10.0,
    "insufficient_funds": 14.0,
    "expired_payment_method": 15.0,
    "invalid_payment_details": 8.0,
    "customer_abandoned": 17.0,
    "unknown": 20.0,  # maximum uncertainty gets the maximum points
}
DEFAULT_FAILURE_REASON_POINTS = 20.0  # any reason not in the table above -> treated as "unknown"

HISTORY_WEIGHT = 15.0
HISTORY_MIN_SAMPLE_SIZE = 3  # need at least this many past payments to trust the failure rate
# With fewer than HISTORY_MIN_SAMPLE_SIZE past payments, we don't have enough
# signal to confidently score this customer's history either way, so we use a
# low, conservative default rather than assuming the worst from a single data point.
HISTORY_INSUFFICIENT_DATA_POINTS = HISTORY_WEIGHT * 0.3

RETRY_WEIGHT = 7.0
RETRY_POINTS_PER_ATTEMPT = 3.0  # capped at RETRY_WEIGHT

PAYMENT_METHOD_WEIGHT = 3.0
PAYMENT_METHOD_POINTS: dict[str, float] = {
    "card": 0.0,
    "upi": 0.5,
    "netbanking": 1.5,
    "wallet": 2.0,
}
DEFAULT_PAYMENT_METHOD_POINTS = PAYMENT_METHOD_WEIGHT  # unrecognized method -> most uncertain

# Risk level thresholds, applied to the final 0-100 risk_score.
RISK_LEVEL_HIGH_THRESHOLD = 60
RISK_LEVEL_MEDIUM_THRESHOLD = 30
# score >= 60          -> HIGH
# 30 <= score < 60     -> MEDIUM
# score < 30           -> LOW


@dataclass
class RiskAssessment:
    transaction_id: str
    risk_score: int
    risk_level: str
    revenue_at_risk: float
    reasons: list[str] = field(default_factory=list)

    @property
    def explanation(self) -> str:
        return "\n".join(f"- {reason}" for reason in self.reasons)


def _risk_level_for(score: float) -> str:
    if score >= RISK_LEVEL_HIGH_THRESHOLD:
        return "HIGH"
    if score >= RISK_LEVEL_MEDIUM_THRESHOLD:
        return "MEDIUM"
    return "LOW"


def _amount_component(amount: float) -> tuple[float, str]:
    component = min(AMOUNT_WEIGHT, (amount / AMOUNT_REFERENCE) * AMOUNT_WEIGHT)
    if amount >= AMOUNT_REFERENCE:
        reason = f"Transaction value (₹{amount:,.0f}) is at or above the high-value reference (₹{AMOUNT_REFERENCE:,.0f})."
    elif amount >= AMOUNT_REFERENCE * 0.1:
        reason = f"Transaction value (₹{amount:,.0f}) is significant."
    else:
        reason = f"Transaction value (₹{amount:,.0f}) is relatively low."
    return component, reason


def _failure_reason_component(failure_reason: Optional[str]) -> tuple[float, str]:
    if not failure_reason:
        return 0.0, "No failure reason recorded."
    key = failure_reason.strip().lower()
    points = FAILURE_REASON_POINTS.get(key, DEFAULT_FAILURE_REASON_POINTS)
    if key in FAILURE_REASON_POINTS:
        reason = f"Transaction failed due to: {failure_reason}."
    else:
        reason = f"Transaction failed due to an unrecognized reason ('{failure_reason}'); treated as high-uncertainty."
    return points, reason


def _history_component(customer: Optional[Customer]) -> tuple[float, str]:
    if customer is None:
        return (
            HISTORY_INSUFFICIENT_DATA_POINTS,
            "No customer history available; using a conservative default.",
        )
    total = customer.previous_successes + customer.previous_failures
    if total < HISTORY_MIN_SAMPLE_SIZE:
        return (
            HISTORY_INSUFFICIENT_DATA_POINTS,
            f"Customer has too few past payments ({total}) to reliably assess history; "
            f"using a conservative default.",
        )
    failure_rate = customer.previous_failures / total
    component = failure_rate * HISTORY_WEIGHT
    if failure_rate <= 0.2:
        reason = (
            f"Customer has a strong payment history "
            f"({customer.previous_successes} successful, {customer.previous_failures} failed)."
        )
    elif failure_rate >= 0.6:
        reason = (
            f"Customer has a weak payment history "
            f"({customer.previous_successes} successful, {customer.previous_failures} failed)."
        )
    else:
        reason = (
            f"Customer has a mixed payment history "
            f"({customer.previous_successes} successful, {customer.previous_failures} failed)."
        )
    return component, reason


def _retry_component(retry_count: int) -> tuple[float, str]:
    component = min(RETRY_WEIGHT, retry_count * RETRY_POINTS_PER_ATTEMPT)
    if retry_count == 0:
        reason = "No retry has been attempted yet."
    else:
        reason = f"{retry_count} retry attempt(s) already made without success."
    return component, reason


def _payment_method_component(payment_method: str) -> tuple[float, str]:
    key = payment_method.strip().lower()
    points = PAYMENT_METHOD_POINTS.get(key, DEFAULT_PAYMENT_METHOD_POINTS)
    reason = f"Payment method: {payment_method}."
    return points, reason


def assess_risk(transaction: Transaction, customer: Optional[Customer] = None) -> RiskAssessment:
    """
    Compute a deterministic, explainable risk assessment for a single transaction.

    - If the transaction already succeeded, there is nothing at risk: score 0.
    - If the associated customer has opted out, we do not treat this as an
      active recovery opportunity: revenue_at_risk and risk_score are both 0,
      and the explanation says why. (Design decision for Phase 2 — see README.)
    - Otherwise, the score is the sum of five weighted, documented components.
    """
    if transaction.status == "success":
        return RiskAssessment(
            transaction_id=transaction.transaction_id,
            risk_score=0,
            risk_level="LOW",
            revenue_at_risk=0.0,
            reasons=["Transaction already succeeded; there is no revenue at risk."],
        )

    if customer is not None and customer.opted_out:
        return RiskAssessment(
            transaction_id=transaction.transaction_id,
            risk_score=0,
            risk_level="LOW",
            revenue_at_risk=0.0,
            reasons=[
                "Customer has opted out of contact; this transaction is excluded from "
                "active recovery pursuit regardless of other risk factors."
            ],
        )

    reasons: list[str] = []

    amount_pts, amount_reason = _amount_component(transaction.amount)
    reasons.append(amount_reason)

    failure_pts, failure_reason_text = _failure_reason_component(transaction.failure_reason)
    reasons.append(failure_reason_text)

    history_pts, history_reason = _history_component(customer)
    reasons.append(history_reason)

    retry_pts, retry_reason = _retry_component(transaction.retry_count)
    reasons.append(retry_reason)

    payment_pts, payment_reason = _payment_method_component(transaction.payment_method)
    reasons.append(payment_reason)

    raw_score = amount_pts + failure_pts + history_pts + retry_pts + payment_pts
    score = max(0, min(100, round(raw_score)))

    return RiskAssessment(
        transaction_id=transaction.transaction_id,
        risk_score=score,
        risk_level=_risk_level_for(score),
        revenue_at_risk=float(transaction.amount),
        reasons=reasons,
    )
