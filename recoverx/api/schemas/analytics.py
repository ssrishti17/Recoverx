"""Pydantic response schemas for the analytics endpoint. Field names mirror
recoverx/analytics/engine.py's dataclasses field-for-field."""
from pydantic import BaseModel


class CategoryBreakdownResponse(BaseModel):
    count: int
    revenue_at_risk: float
    simulated_recovery: float


class AnalyticsSummaryResponse(BaseModel):
    total_cases: int
    total_revenue_at_risk: float
    total_simulated_recovery: float
    total_simulated_cost: float
    net_simulated_recovery: float
    recovery_rate: float
    by_root_cause: dict[str, CategoryBreakdownResponse]
    by_final_action: dict[str, CategoryBreakdownResponse]
    by_risk_level: dict[str, CategoryBreakdownResponse]
    by_policy_decision: dict[str, int]
