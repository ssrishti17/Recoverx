"""
Pydantic schemas for the Phase 15 AI Agent API.

Reuses every Phase 7 sub-schema that still applies (`RiskAssessmentResponse`,
`DiagnosisResultResponse`, `DecisionResultResponse`, `PolicyDecisionResponse`,
`SimulationResultResponse`) rather than redefining them — only genuinely new
Phase 15 shapes (agent, guardrails, explanation, audit, merchant policy) get
new classes here.

NOTE: like `recoverx/api/schemas/recovery.py`, this module requires
`pydantic` and is not imported by the pure-Python core or its tests.
"""
from typing import Optional

from pydantic import BaseModel

from recoverx.api.schemas.recovery import (
    RecoveryAnalyzeRequest,
    RiskAssessmentResponse,
    DiagnosisResultResponse,
    DecisionResultResponse,
    PolicyDecisionResponse,
    SimulationResultResponse,
)


# --- Request: identical shape to the Phase 7 request, new name for clarity ---

class AgentAnalyzeRequest(RecoveryAnalyzeRequest):
    """Same customer+transaction shape as `RecoveryAnalyzeRequest` — no new
    fields. Kept as a distinct name so the OpenAPI docs clearly label which
    endpoint it belongs to; the route itself never duplicates validation."""


# --- AI Agent (Part 1) ---

class AlternativeActionResponse(BaseModel):
    action: str
    score: float


class AgentResultResponse(BaseModel):
    transaction_id: str
    diagnosis: str
    confidence: float
    evidence: list[str]
    recommended_action: str
    reasoning: str
    alternative_actions: list[AlternativeActionResponse]
    provider: str


# --- Guardrails (Part 3) ---

class GuardrailCheckResponse(BaseModel):
    rule: str
    passed: bool
    message: str


class GuardrailResultResponse(BaseModel):
    transaction_id: str
    checks: list[GuardrailCheckResponse]
    stopped: bool
    stop_reason: Optional[str]
    final_action: str
    allowed: bool
    narrowed: bool
    summary: str  # "ALLOWED" | "BLOCKED"


# --- Merchant policy (Part 4) ---

class MerchantPolicyResponse(BaseModel):
    max_retries: int
    min_recovery_probability: float
    min_expected_recovery_value: float
    allowed_actions: list[str]
    customer_opt_out_protection: bool
    automatic_action_enabled: bool


# --- Explainability (Part 2) ---

class AlternativeScoreResponse(BaseModel):
    action: str
    score: float
    selected: bool
    note: Optional[str] = None


class ExplanationResponse(BaseModel):
    transaction_id: str
    headline: str
    selected_action: str
    stopped: bool
    stop_reason: Optional[str]
    reasons: list[str]
    alternatives: list[AlternativeScoreResponse]


# --- Audit timeline (Part 5) ---

class AuditEventResponse(BaseModel):
    case_id: str
    event_type: str
    actor: str
    previous_state: Optional[str]
    new_state: Optional[str]
    reason: Optional[str]
    metadata: dict
    created_at: str


# --- Combined single-transaction response (Part 8) ---

class AgentAnalyzeResponse(BaseModel):
    transaction_id: str
    risk: RiskAssessmentResponse
    diagnosis: DiagnosisResultResponse
    agent: AgentResultResponse
    decision: DecisionResultResponse
    policy: PolicyDecisionResponse
    guardrails: GuardrailResultResponse
    simulation: SimulationResultResponse
    explanation: ExplanationResponse
    audit_timeline: list[AuditEventResponse]


# --- Batch evaluation (Part 6 & 7) ---

class AgentEvaluationReportResponse(BaseModel):
    total_cases: int
    total_revenue_at_risk: float
    eligible_cases: int
    recovery_attempts: int
    successful_recoveries: int
    recovery_rate: Optional[float]
    revenue_recovered: float
    revenue_recovery_percentage: float
    blocked_actions: int
    customer_opt_outs: int
    stopped_cases: int
    average_recovery_value: float
