"""
Analytics Engine.

Answers: "Across every case analyzed so far, where is revenue at risk, and
how much of it did RecoverX simulate recovering?"

    Iterable[PipelineResult]
                |
            summarize()
                |
        AnalyticsSummary

Deliberately decoupled from *how* those PipelineResults were collected —
this module takes any iterable of them and aggregates. The API layer decides
where they come from (currently the in-memory store in recoverx/api/store.py);
this function doesn't know or care, and never touches the database itself.

All figures here are aggregates of SIMULATED outcomes (see Phase 6) — never
claim this represents real-world recovered revenue. The API response layer
is responsible for keeping that distinction visible to API consumers.
"""
from dataclasses import dataclass, field
from typing import Iterable


@dataclass
class CategoryBreakdown:
    count: int = 0
    revenue_at_risk: float = 0.0
    simulated_recovery: float = 0.0


@dataclass
class AnalyticsSummary:
    total_cases: int = 0
    total_revenue_at_risk: float = 0.0
    total_simulated_recovery: float = 0.0
    total_simulated_cost: float = 0.0
    net_simulated_recovery: float = 0.0
    # Revenue-weighted: what fraction of at-risk revenue was simulated as
    # recovered. 0.0 when there was no revenue at risk to begin with (avoids
    # a division by zero reading as 100% or crashing).
    recovery_rate: float = 0.0
    by_root_cause: dict[str, CategoryBreakdown] = field(default_factory=dict)
    by_final_action: dict[str, CategoryBreakdown] = field(default_factory=dict)
    by_risk_level: dict[str, CategoryBreakdown] = field(default_factory=dict)
    by_policy_decision: dict[str, int] = field(default_factory=dict)


def _bump(breakdown_map: dict[str, CategoryBreakdown], key: str, revenue_at_risk: float, recovery: float) -> None:
    entry = breakdown_map.setdefault(key, CategoryBreakdown())
    entry.count += 1
    entry.revenue_at_risk += revenue_at_risk
    entry.simulated_recovery += recovery


def summarize(results: Iterable) -> AnalyticsSummary:
    """
    Aggregate a collection of PipelineResult objects (recoverx.api.pipeline.PipelineResult)
    into an AnalyticsSummary. Deterministic: same input collection (in any
    order) always produces the same totals — order doesn't matter for a sum.
    """
    summary = AnalyticsSummary()

    for result in results:
        summary.total_cases += 1
        revenue_at_risk = result.risk.revenue_at_risk
        recovery = result.simulation.simulated_recovery_amount
        cost = result.simulation.simulated_cost

        summary.total_revenue_at_risk += revenue_at_risk
        summary.total_simulated_recovery += recovery
        summary.total_simulated_cost += cost

        _bump(summary.by_root_cause, result.diagnosis.root_cause, revenue_at_risk, recovery)
        _bump(summary.by_final_action, result.policy.final_action, revenue_at_risk, recovery)
        _bump(summary.by_risk_level, result.risk.risk_level, revenue_at_risk, recovery)

        summary.by_policy_decision[result.policy.decision] = (
            summary.by_policy_decision.get(result.policy.decision, 0) + 1
        )

    summary.net_simulated_recovery = round(summary.total_simulated_recovery - summary.total_simulated_cost, 2)
    if summary.total_revenue_at_risk > 0:
        summary.recovery_rate = round(summary.total_simulated_recovery / summary.total_revenue_at_risk, 4)

    # Round the running totals for a cleaner API response (aggregation itself
    # happens on the raw floats above, so rounding here never compounds error).
    summary.total_revenue_at_risk = round(summary.total_revenue_at_risk, 2)
    summary.total_simulated_recovery = round(summary.total_simulated_recovery, 2)
    summary.total_simulated_cost = round(summary.total_simulated_cost, 2)

    return summary
