"""Pydantic response schemas for the evaluation endpoint. Field names mirror
recoverx/evaluation/engine.py's dataclasses field-for-field."""
from typing import Optional

from pydantic import BaseModel


class PolicyDecisionBucketResponse(BaseModel):
    count: int
    revenue_at_risk: float
    simulated_recovery: float


class EvaluationReportResponse(BaseModel):
    total_cases: int
    total_revenue_at_risk: float
    baseline_total_recovered: float
    baseline_total_cost: float
    baseline_net_recovered: float
    recoverx_total_recovered: float
    recoverx_total_cost: float
    recoverx_net_recovered: float
    improvement_fraction: Optional[float]
    recoverx_by_policy_decision: dict[str, PolicyDecisionBucketResponse]
