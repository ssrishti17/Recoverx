"""
Evaluation API route.

Thin: generates a synthetic dataset and calls ONLY
recoverx.evaluation.engine.evaluate(). No aggregation or dataset-generation
logic lives here.

IMPORTANT — read before interpreting this endpoint's numbers: every figure
is a SIMULATED outcome (Phase 6), computed over a SYNTHETIC dataset (this
phase) — never real historical or business revenue, and never a claim about
real merchant data. See recoverx/evaluation/engine.py's module docstring for
why recoverx_net_recovered can legitimately be lower than the naive
baseline's — it is not a bug.
"""
from fastapi import APIRouter, HTTPException

from recoverx.dataset.generator import generate_synthetic_dataset, DEFAULT_SEED
from recoverx.evaluation.engine import evaluate
from recoverx.api.schemas.evaluation import EvaluationReportResponse, PolicyDecisionBucketResponse

router = APIRouter(prefix="/api/v1", tags=["evaluation"])

# Upper bound to keep this a fast, synchronous request rather than something
# that needs a background job — 5000 cases evaluate in well under a second
# in local testing; this cap is a generous safety margin above that.
MAX_EVALUATION_CASES = 20_000


@router.get("/evaluation/report", response_model=EvaluationReportResponse)
def get_evaluation_report(n: int = 1000, seed: int = DEFAULT_SEED) -> EvaluationReportResponse:
    """
    Generate `n` synthetic transactions (deterministic for a given `seed`)
    and report SIMULATED baseline-vs-RecoverX totals over them.
    """
    if n <= 0:
        raise HTTPException(status_code=422, detail="'n' must be a positive integer.")
    if n > MAX_EVALUATION_CASES:
        raise HTTPException(
            status_code=422,
            detail=f"'n' must not exceed {MAX_EVALUATION_CASES} for a synchronous request.",
        )

    cases = generate_synthetic_dataset(n=n, seed=seed)
    report = evaluate([(c.transaction, c.customer) for c in cases])

    return EvaluationReportResponse(
        total_cases=report.total_cases,
        total_revenue_at_risk=report.total_revenue_at_risk,
        baseline_total_recovered=report.baseline_total_recovered,
        baseline_total_cost=report.baseline_total_cost,
        baseline_net_recovered=report.baseline_net_recovered,
        recoverx_total_recovered=report.recoverx_total_recovered,
        recoverx_total_cost=report.recoverx_total_cost,
        recoverx_net_recovered=report.recoverx_net_recovered,
        improvement_fraction=report.improvement_fraction,
        recoverx_by_policy_decision={
            key: PolicyDecisionBucketResponse(
                count=b.count, revenue_at_risk=b.revenue_at_risk, simulated_recovery=b.simulated_recovery
            )
            for key, b in report.recoverx_by_policy_decision.items()
        },
    )
