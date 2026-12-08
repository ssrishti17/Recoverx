"""
Analytics API route.

Thin, same discipline as routes/recovery.py: calls ONLY
recoverx.analytics.engine.summarize() and maps the result to a response
schema. No aggregation logic lives here.
"""
from fastapi import APIRouter

from recoverx.analytics.engine import summarize
from recoverx.api.store import RECENT_RESULTS
from recoverx.api.schemas.analytics import AnalyticsSummaryResponse, CategoryBreakdownResponse

router = APIRouter(prefix="/api/v1", tags=["analytics"])


@router.get("/analytics/summary", response_model=AnalyticsSummaryResponse)
def get_analytics_summary() -> AnalyticsSummaryResponse:
    """
    Aggregate every case analyzed so far (both workflows) into summary
    figures. All numbers here are aggregates of SIMULATED outcomes — see
    each case's own `simulation.message` for the per-case disclosure; this
    endpoint additionally makes clear via its own field names
    (`simulated_recovery`, not `recovered`) that these are not real-world
    financial figures.
    """
    summary = summarize(RECENT_RESULTS.values())

    def to_breakdown(d: dict) -> dict[str, CategoryBreakdownResponse]:
        return {
            key: CategoryBreakdownResponse(
                count=v.count, revenue_at_risk=v.revenue_at_risk, simulated_recovery=v.simulated_recovery
            )
            for key, v in d.items()
        }

    return AnalyticsSummaryResponse(
        total_cases=summary.total_cases,
        total_revenue_at_risk=summary.total_revenue_at_risk,
        total_simulated_recovery=summary.total_simulated_recovery,
        total_simulated_cost=summary.total_simulated_cost,
        net_simulated_recovery=summary.net_simulated_recovery,
        recovery_rate=summary.recovery_rate,
        by_root_cause=to_breakdown(summary.by_root_cause),
        by_final_action=to_breakdown(summary.by_final_action),
        by_risk_level=to_breakdown(summary.by_risk_level),
        by_policy_decision=summary.by_policy_decision,
    )
