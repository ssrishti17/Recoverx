"""
Synthetic Dataset Generator.

Produces a realistic, deterministic population of (Transaction, Customer)
pairs for evaluating the recovery pipeline at scale. Uses a seeded
`random.Random` instance — never the global `random` module — so the exact
same seed always produces the exact same dataset, byte for byte.

IMPORTANT — no fabricated outcome labels: this generator does NOT decide
whether any transaction "would have been recovered." That would mean
inventing a ground truth the pipeline is then graded against, which this
project's anti-hallucination principle rules out. Instead, "ground truth"
here is empirical: whatever the deterministic Simulator (Phase 6) actually
computes when a transaction is run through the real pipeline (or through the
baseline strategy) IS the outcome for that case — computed, never invented.
The generator's only job is producing a realistic INPUT population.

Documented correlations (all deliberate scripted assumptions, not derived
from any real dataset):
  - Customers are drawn from three profiles — "loyal", "new", "problem" —
    each with a different previous_successes/previous_failures distribution.
    This is what creates realistic customer-history spread, not just uniform
    randomness.
  - failure_reason is weighted per profile: loyal customers skew toward
    transient causes (temporary_bank_failure, bank_unavailable) since even
    good customers hit temporary snags; problem-profile customers skew
    toward customer-side causes (insufficient_funds, invalid_payment_details).
  - amount is drawn from three weighted bands (low/medium/high) rather than
    uniformly, so the dataset has a realistic long tail of high-value cases
    without them dominating.
  - retry_count skews toward 0 (most transactions are a fresh failure, not
    already-retried), and opted_out is a small (~4%) minority.
  - ~8% of generated transactions are already `status="success"` — a
    realistic mixed feed includes some already-resolved cases, not only
    failures — to exercise the terminal/no-action path during evaluation.
"""
import random
from dataclasses import dataclass

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction

DEFAULT_SEED = 42

_PROFILES = ["loyal", "new", "problem"]
_PROFILE_WEIGHTS = [0.45, 0.30, 0.25]

_FAILURE_REASONS_BY_PROFILE = {
    "loyal": {
        "temporary_bank_failure": 0.35,
        "bank_unavailable": 0.20,
        "expired_payment_method": 0.20,
        "insufficient_funds": 0.10,
        "invalid_payment_details": 0.10,
        "customer_abandoned": 0.05,
    },
    "new": {
        "temporary_bank_failure": 0.20,
        "bank_unavailable": 0.10,
        "expired_payment_method": 0.10,
        "insufficient_funds": 0.20,
        "invalid_payment_details": 0.25,
        "customer_abandoned": 0.15,
    },
    "problem": {
        "temporary_bank_failure": 0.10,
        "bank_unavailable": 0.10,
        "expired_payment_method": 0.10,
        "insufficient_funds": 0.35,
        "invalid_payment_details": 0.25,
        "customer_abandoned": 0.10,
    },
}

_PAYMENT_METHOD_WEIGHTS = {"card": 0.40, "upi": 0.35, "netbanking": 0.15, "wallet": 0.10}

# amount bands: (low, high, weight) -- INR
_AMOUNT_BANDS = [
    (99, 2000, 0.55),
    (2000, 25000, 0.35),
    (25000, 500000, 0.10),
]

_ALREADY_SUCCESSFUL_FRACTION = 0.08
_OPTED_OUT_FRACTION = 0.04


def _weighted_choice(rng: random.Random, weighted: dict) -> str:
    keys = list(weighted.keys())
    weights = list(weighted.values())
    return rng.choices(keys, weights=weights, k=1)[0]


def _draw_profile_history(rng: random.Random, profile: str) -> tuple[int, int]:
    if profile == "loyal":
        return rng.randint(5, 20), rng.randint(0, 3)
    if profile == "new":
        return rng.randint(0, 2), rng.randint(0, 2)
    # "problem"
    return rng.randint(0, 5), rng.randint(4, 15)


def _draw_amount(rng: random.Random) -> float:
    bands = _AMOUNT_BANDS
    weights = [b[2] for b in bands]
    low, high, _ = rng.choices(bands, weights=weights, k=1)[0]
    return round(rng.uniform(low, high), 2)


def _draw_retry_count(rng: random.Random) -> int:
    # Skewed toward 0: most generated failures are "fresh," not already-retried.
    return rng.choices([0, 1, 2, 3, 4], weights=[0.55, 0.20, 0.12, 0.08, 0.05], k=1)[0]


@dataclass
class SyntheticCase:
    transaction: Transaction
    customer: Customer
    profile: str  # the scripted customer profile used to generate this case — for
    # dataset documentation/inspection only, not consumed by any engine


def generate_synthetic_dataset(n: int = 5000, seed: int = DEFAULT_SEED) -> list[SyntheticCase]:
    """
    Generate `n` deterministic synthetic (Transaction, Customer) cases.
    Same (n, seed) always produces byte-for-byte identical output.
    """
    if n <= 0:
        raise ValueError(f"'n' must be a positive integer, got: {n!r}")

    rng = random.Random(seed)
    cases: list[SyntheticCase] = []

    for i in range(n):
        customer_id = f"CUST-{i:06d}"
        transaction_id = f"TXN-{i:06d}"

        profile = _weighted_choice(rng, dict(zip(_PROFILES, _PROFILE_WEIGHTS)))
        successes, failures = _draw_profile_history(rng, profile)
        opted_out = rng.random() < _OPTED_OUT_FRACTION

        customer = Customer(
            customer_id=customer_id,
            segment={"loyal": "high_value", "new": "new", "problem": "at_risk"}[profile],
            previous_successes=successes,
            previous_failures=failures,
            opted_out=opted_out,
        )

        amount = _draw_amount(rng)
        payment_method = _weighted_choice(rng, _PAYMENT_METHOD_WEIGHTS)

        already_successful = rng.random() < _ALREADY_SUCCESSFUL_FRACTION
        if already_successful:
            transaction = Transaction(
                transaction_id=transaction_id,
                customer_id=customer_id,
                amount=amount,
                payment_method=payment_method,
                status="success",
                retry_count=0,
            )
        else:
            failure_reason = _weighted_choice(rng, _FAILURE_REASONS_BY_PROFILE[profile])
            retry_count = _draw_retry_count(rng)
            transaction = Transaction(
                transaction_id=transaction_id,
                customer_id=customer_id,
                amount=amount,
                payment_method="unknown" if failure_reason == "customer_abandoned" else payment_method,
                status="failed",
                failure_reason=failure_reason,
                retry_count=retry_count,
            )

        cases.append(SyntheticCase(transaction=transaction, customer=customer, profile=profile))

    return cases
