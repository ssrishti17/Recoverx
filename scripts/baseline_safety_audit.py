"""
Safety audit of the naive "always retry once" baseline.

The evaluation report shows the baseline recovering more simulated revenue
than RecoverX. This script measures WHY: it replays the baseline's retries
through the real Policy Engine and reports how many of them (and how much of
the baseline's simulated recovery) the default policy would have blocked or
sent to a human for approval. Everything is synthetic and deterministic.
Note: RecoverX simulates no recovery for escalated cases until a human
approves them, so this explains the gap; it does not claim those retries
would have been wrong.

    python3 scripts/baseline_safety_audit.py            # n=5000, seed=42
    python3 scripts/baseline_safety_audit.py 2000 7
"""
import sys
from collections import Counter

from recoverx.dataset.generator import DEFAULT_SEED, generate_synthetic_dataset
from recoverx.decision.engine import RETRY_PAYMENT, DecisionResult, compare_all_candidates
from recoverx.diagnosis.engine import diagnose
from recoverx.evaluation.engine import BASELINE_REASON, run_baseline_retry
from recoverx.policy.engine import evaluate_policy
from recoverx.risk_engine.engine import assess_risk


def audit(n: int = 5000, seed: int = DEFAULT_SEED) -> dict:
    cases = generate_synthetic_dataset(n=n, seed=seed)
    verdicts: Counter = Counter()
    recovered_by_verdict: Counter = Counter()
    retries = 0

    for case in cases:
        txn, customer = case.transaction, case.customer
        if txn.status == "success":
            continue
        risk = assess_risk(txn, customer)
        diagnosis = diagnose(txn, customer, risk)
        candidate = {c.action: c for c in compare_all_candidates(txn, diagnosis, customer)}.get(RETRY_PAYMENT)
        if candidate is None:
            continue  # the baseline itself does nothing here
        retries += 1
        decision = DecisionResult(
            transaction_id=txn.transaction_id, recommended_action=RETRY_PAYMENT,
            recovery_probability=candidate.recovery_probability, expected_recovery=candidate.expected_recovery,
            intervention_cost=candidate.intervention_cost, expected_net_recovery=candidate.expected_net_recovery,
            confidence=1.0, reason=BASELINE_REASON, alternatives=[],
        )
        policy = evaluate_policy(txn, decision, customer, diagnosis, risk)
        verdict = "ESCALATE" if policy.escalation_required else policy.decision
        verdicts[verdict] += 1
        recovered_by_verdict[verdict] += run_baseline_retry(txn, customer, diagnosis).simulated_recovery_amount

    total_recovered = sum(recovered_by_verdict.values())
    gated_recovered = total_recovered - recovered_by_verdict["ALLOW"]
    return {
        "cases": n,
        "baseline_retries": retries,
        "policy_verdicts_on_baseline_retries": dict(verdicts),
        "baseline_simulated_recovery": round(total_recovered, 2),
        "baseline_recovery_needing_human_approval_or_blocked": round(gated_recovered, 2),
        "share_of_baseline_recovery_needing_human_approval_or_blocked": round(gated_recovered / total_recovered, 4) if total_recovered else 0.0,
    }


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_SEED
    for key, value in audit(n, seed).items():
        print(f"{key}: {value}")
