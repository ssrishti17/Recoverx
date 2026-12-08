"""
Checkout Abandonment Detector.

Answers: "Is this checkout actually an abandonment recovery opportunity?" —
deterministically, given an explicit reference time (never datetime.now()
inside the core logic, so this stays testable and reproducible).

    CheckoutSession + reference_time
                |
        detect_abandonment()
                |
        AbandonmentAssessment

Distinguishes:
  A. Active checkout       -> is_abandoned=False (still within the window)
  B. Completed checkout    -> is_abandoned=False (payment_status == "success")
  C. Failed payment        -> is_abandoned=False (belongs to the OTHER
                               workflow — failed-payment recovery — not this one;
                               see module docstring in recoverx/api/pipeline.py)
  D. Abandoned checkout     -> is_abandoned=True
  E. Invalid checkout data  -> rejected at CheckoutSession construction (Phase 1
                               model style), never reaches this function

Never fabricates a specific abandonment cause beyond what the data proves —
see REASON constants below.
"""
from dataclasses import dataclass, field
from datetime import datetime

from recoverx.checkout.models import CheckoutSession

# Named, documented threshold: how long a checkout can sit with no payment
# attempt before it's considered abandoned rather than merely "in progress."
# 30 minutes is a reasonable default for a browsing/decision window without
# being so short that ordinary hesitation gets misclassified as abandonment.
ABANDONMENT_THRESHOLD_MINUTES = 30

# Controlled vocabulary for abandonment_reason. Given this MVP's minimal data
# model (no cart-vs-payment-page stage tracking), only PAYMENT_NOT_ATTEMPTED
# and UNKNOWN are actually reachable today — the other three are defined now
# so the vocabulary doesn't need to change when a future phase adds richer
# session/stage data, but detect_abandonment() never returns them yet.
PAYMENT_PAGE_ABANDONMENT = "PAYMENT_PAGE_ABANDONMENT"  # reserved: needs stage tracking
TIMEOUT = "TIMEOUT"  # reserved: needs stage tracking
USER_LEFT_CHECKOUT = "USER_LEFT_CHECKOUT"  # reserved: needs explicit exit signal
PAYMENT_NOT_ATTEMPTED = "PAYMENT_NOT_ATTEMPTED"  # reachable: provable from payment_attempted=False
UNKNOWN = "UNKNOWN"  # reachable: fallback when we can't say more than "abandoned"


@dataclass
class AbandonmentAssessment:
    checkout_id: str
    is_abandoned: bool
    abandonment_reason: str | None
    abandonment_age_minutes: float
    amount_at_risk: float
    explanation: str
    evidence: list[str] = field(default_factory=list)


def detect_abandonment(checkout: CheckoutSession, reference_time: datetime) -> AbandonmentAssessment:
    """
    Deterministically classify a checkout session as abandoned or not, as of
    `reference_time`. Same (checkout, reference_time) input always produces
    the same output — no wall-clock access inside this function.
    """
    if not isinstance(reference_time, datetime) or reference_time.tzinfo is None:
        raise ValueError("'reference_time' must be a timezone-aware datetime")

    evidence: list[str] = [f"payment_attempted = {checkout.payment_attempted}"]

    if checkout.payment_status == "success":
        evidence.append("payment_status = success")
        return AbandonmentAssessment(
            checkout_id=checkout.checkout_id,
            is_abandoned=False,
            abandonment_reason=None,
            abandonment_age_minutes=0.0,
            amount_at_risk=0.0,
            explanation="Checkout completed successfully; there is no recovery opportunity.",
            evidence=evidence,
        )

    if checkout.payment_status == "failed":
        evidence.append("payment_status = failed")
        return AbandonmentAssessment(
            checkout_id=checkout.checkout_id,
            is_abandoned=False,
            abandonment_reason=None,
            abandonment_age_minutes=0.0,
            amount_at_risk=0.0,
            explanation=(
                "Payment was attempted and failed; this belongs to the failed-payment "
                "recovery workflow, not checkout abandonment."
            ),
            evidence=evidence,
        )

    # payment_status is None here (payment never attempted, per CheckoutSession's
    # own validation invariant) -- the only question left is how long it's been inactive.
    age_minutes = (reference_time - checkout.last_activity_at).total_seconds() / 60.0
    if age_minutes < 0:
        raise ValueError(
            "'reference_time' is before 'checkout.last_activity_at'; cannot evaluate abandonment"
        )

    evidence.append(f"last_activity_at = {checkout.last_activity_at.isoformat()}")
    evidence.append(f"reference_time = {reference_time.isoformat()}")
    evidence.append(
        f"inactivity = {age_minutes:.1f} minutes (abandonment threshold = {ABANDONMENT_THRESHOLD_MINUTES})"
    )

    if age_minutes < ABANDONMENT_THRESHOLD_MINUTES:
        return AbandonmentAssessment(
            checkout_id=checkout.checkout_id,
            is_abandoned=False,
            abandonment_reason=None,
            abandonment_age_minutes=age_minutes,
            amount_at_risk=0.0,
            explanation=(
                f"Checkout is still within the {ABANDONMENT_THRESHOLD_MINUTES}-minute active "
                f"window; not yet considered abandoned."
            ),
            evidence=evidence,
        )

    reason = PAYMENT_NOT_ATTEMPTED if not checkout.payment_attempted else UNKNOWN
    return AbandonmentAssessment(
        checkout_id=checkout.checkout_id,
        is_abandoned=True,
        abandonment_reason=reason,
        abandonment_age_minutes=age_minutes,
        amount_at_risk=checkout.amount,
        explanation=(
            f"Checkout became inactive for {age_minutes:.1f} minutes, beyond the "
            f"{ABANDONMENT_THRESHOLD_MINUTES}-minute threshold; exact cause beyond "
            f"inactivity and no payment attempt is unknown."
        ),
        evidence=evidence,
    )
