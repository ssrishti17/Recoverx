"""
Diagnosis Engine.

Answers ONE question only: "WHAT IS WRONG?" — never "what should we do about it?"
(That's the Decision Engine's job, in Phase 4. This module must not import it,
and must not select or suggest a recovery action.)

    Transaction + Customer + RiskAssessment
                    |
              Diagnosis Engine
                    |
              DiagnosisResult

Design principles (same discipline as the Risk Engine in Phase 2):
  - Deterministic: same input -> same output, always.
  - Explainable: every conclusion cites the actual input fields behind it.
  - Reproducible: no randomness, no hidden state, no clock/time dependence.
  - Decoupled from storage: this module does not import sqlite3 or
    recoverx.database, and never will. It only accepts plain model objects.
  - Safe on incomplete data: missing customer info degrades confidence rather
    than crashing or guessing.

Confidence is a **rule-based** score reflecting how directly the available
evidence supports the classification. It is NOT a statistically trained
probability — no model has been fit to historical outcomes yet. A later ML
phase may replace or supplement this number; until then, treat it purely as
"how much the deterministic rules trust this conclusion," not as a
frequentist likelihood of anything.
"""
from dataclasses import dataclass, field
from typing import Optional

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.risk_engine.engine import RiskAssessment

# ---------------------------------------------------------------------------
# Supported root causes.
# ---------------------------------------------------------------------------
TEMPORARY_PAYMENT_FAILURE = "TEMPORARY_PAYMENT_FAILURE"
EXPIRED_PAYMENT_METHOD = "EXPIRED_PAYMENT_METHOD"
INSUFFICIENT_FUNDS = "INSUFFICIENT_FUNDS"
INVALID_PAYMENT_DETAILS = "INVALID_PAYMENT_DETAILS"
BANK_UNAVAILABLE = "BANK_UNAVAILABLE"
CHECKOUT_ABANDONMENT = "CHECKOUT_ABANDONMENT"
UNKNOWN = "UNKNOWN"
# Special status, not a failure category: the transaction already succeeded,
# so there is nothing to diagnose. Documented separately from the 7 failure
# categories above because it means "no diagnosis needed," not "cause unknown."
NO_ACTIVE_FAILURE = "NO_ACTIVE_FAILURE"

ALL_ROOT_CAUSES = {
    TEMPORARY_PAYMENT_FAILURE,
    EXPIRED_PAYMENT_METHOD,
    INSUFFICIENT_FUNDS,
    INVALID_PAYMENT_DETAILS,
    BANK_UNAVAILABLE,
    CHECKOUT_ABANDONMENT,
    UNKNOWN,
    NO_ACTIVE_FAILURE,
}

# failure_reason string (as stored on Transaction) -> root cause category.
# This is the primary signal. Anything not in this table is classified UNKNOWN
# rather than guessed.
FAILURE_REASON_TO_ROOT_CAUSE: dict[str, str] = {
    "temporary_bank_failure": TEMPORARY_PAYMENT_FAILURE,
    "bank_unavailable": BANK_UNAVAILABLE,
    "expired_payment_method": EXPIRED_PAYMENT_METHOD,
    "insufficient_funds": INSUFFICIENT_FUNDS,
    "invalid_payment_details": INVALID_PAYMENT_DETAILS,
    "customer_abandoned": CHECKOUT_ABANDONMENT,
}

ROOT_CAUSE_DESCRIPTIONS: dict[str, str] = {
    TEMPORARY_PAYMENT_FAILURE: "a temporary bank-related failure",
    BANK_UNAVAILABLE: "the payment bank or provider being temporarily unavailable",
    EXPIRED_PAYMENT_METHOD: "an expired payment method",
    INSUFFICIENT_FUNDS: "insufficient funds at the time of payment",
    INVALID_PAYMENT_DETAILS: "invalid payment details entered at checkout",
    CHECKOUT_ABANDONMENT: "the customer abandoning checkout rather than a gateway failure",
    UNKNOWN: "a reason that could not be confidently determined from the available data",
    NO_ACTIVE_FAILURE: "no payment failure — this transaction already succeeded",
}

# Base confidence per root cause: how strongly a recognized failure_reason,
# on its own, supports that classification. Deliberately below 1.0 for every
# real failure category (rule-based judgment is never treated as certainty),
# and lowest for UNKNOWN, since by definition we have the least support there.
BASE_CONFIDENCE: dict[str, float] = {
    TEMPORARY_PAYMENT_FAILURE: 0.85,
    BANK_UNAVAILABLE: 0.85,
    EXPIRED_PAYMENT_METHOD: 0.90,
    INSUFFICIENT_FUNDS: 0.88,
    INVALID_PAYMENT_DETAILS: 0.80,
    CHECKOUT_ABANDONMENT: 0.75,
    UNKNOWN: 0.30,
    NO_ACTIVE_FAILURE: 1.0,  # "status == success" is a fact, not an inference
}

# If retry_count is at/above this AND the root cause is one where repeated
# failure undermines the "temporary" story, confidence is reduced.
RETRY_CONFIDENCE_PENALTY_THRESHOLD = 2
RETRY_CONFIDENCE_PENALTY = 0.15
CAUSES_UNDERMINED_BY_REPEATED_FAILURE = {TEMPORARY_PAYMENT_FAILURE, BANK_UNAVAILABLE}

# If we don't have enough customer history to lean on, confidence dips
# slightly — we're diagnosing with less context, not more.
THIN_HISTORY_SAMPLE_SIZE = 3
THIN_HISTORY_CONFIDENCE_PENALTY = 0.05
NO_CUSTOMER_CONFIDENCE_PENALTY = 0.05


@dataclass
class DiagnosisResult:
    transaction_id: str
    root_cause: str
    confidence: float
    evidence: list[str] = field(default_factory=list)
    eligible_for_recovery: bool = True

    @property
    def explanation(self) -> str:
        description = ROOT_CAUSE_DESCRIPTIONS.get(self.root_cause, self.root_cause)
        sentence = f"The payment failed due to {description}." if self.root_cause != NO_ACTIVE_FAILURE else description.capitalize() + "."
        if not self.eligible_for_recovery and self.root_cause != NO_ACTIVE_FAILURE:
            sentence += " The customer is not eligible for active recovery."
        return sentence


def _clip_confidence(value: float) -> float:
    return max(0.0, min(1.0, round(value, 2)))


def diagnose(
    transaction: Transaction,
    customer: Optional[Customer] = None,
    risk_assessment: Optional[RiskAssessment] = None,
) -> DiagnosisResult:
    """
    Determine the most likely root cause of a failed/recoverable transaction.

    `risk_assessment` is accepted for interface consistency with the pipeline
    (Transaction + Customer + RiskAssessment -> Diagnosis Engine) and is used
    only to enrich the evidence trail (e.g. noting the risk level already
    computed) — it never changes which root cause is chosen. This function
    never touches the database.
    """
    evidence: list[str] = []

    # --- Special case: transaction already succeeded ---
    if transaction.status == "success":
        evidence.append(f"status = {transaction.status}")
        return DiagnosisResult(
            transaction_id=transaction.transaction_id,
            root_cause=NO_ACTIVE_FAILURE,
            confidence=BASE_CONFIDENCE[NO_ACTIVE_FAILURE],
            evidence=evidence,
            eligible_for_recovery=False,
        )

    # --- Determine root cause from failure_reason ---
    raw_reason = transaction.failure_reason
    key = raw_reason.strip().lower() if raw_reason else None
    root_cause = FAILURE_REASON_TO_ROOT_CAUSE.get(key, UNKNOWN) if key else UNKNOWN

    if key and key in FAILURE_REASON_TO_ROOT_CAUSE:
        evidence.append(f"failure_reason = {raw_reason}")
    elif key:
        evidence.append(f"failure_reason = {raw_reason} (not recognized)")
    else:
        evidence.append("failure_reason = <not recorded>")

    confidence = BASE_CONFIDENCE[root_cause]

    evidence.append(f"retry_count = {transaction.retry_count}")
    if (
        root_cause in CAUSES_UNDERMINED_BY_REPEATED_FAILURE
        and transaction.retry_count >= RETRY_CONFIDENCE_PENALTY_THRESHOLD
    ):
        confidence -= RETRY_CONFIDENCE_PENALTY
        evidence.append(
            f"retry_count ({transaction.retry_count}) is high for a '{root_cause}' "
            f"classification, which reduces confidence"
        )

    # --- Fold in customer history, if available ---
    if customer is not None:
        evidence.append(f"previous_successes = {customer.previous_successes}")
        evidence.append(f"previous_failures = {customer.previous_failures}")
        total = customer.previous_successes + customer.previous_failures
        if total < THIN_HISTORY_SAMPLE_SIZE:
            confidence -= THIN_HISTORY_CONFIDENCE_PENALTY
            evidence.append(
                f"only {total} past payment(s) on record, limiting confidence in the diagnosis"
            )
    else:
        confidence -= NO_CUSTOMER_CONFIDENCE_PENALTY
        evidence.append("no customer record available")

    if risk_assessment is not None:
        evidence.append(
            f"risk_level = {risk_assessment.risk_level} (risk_score = {risk_assessment.risk_score})"
        )

    eligible_for_recovery = True
    if customer is not None and customer.opted_out:
        eligible_for_recovery = False
        evidence.append("customer.opted_out = True")

    confidence = _clip_confidence(confidence)

    return DiagnosisResult(
        transaction_id=transaction.transaction_id,
        root_cause=root_cause,
        confidence=confidence,
        evidence=evidence,
        eligible_for_recovery=eligible_for_recovery,
    )
