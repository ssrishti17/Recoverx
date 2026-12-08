"""
Pydantic schemas for the recovery API.

Request schemas mirror the example in the Phase 7 spec (past_success_count /
past_failure_count / etc.) rather than the internal Customer/Transaction field
names directly — the routes layer maps between the two. This keeps the public
API contract stable even if internal model field names ever change.

Response schemas mirror the engine dataclasses field-for-field wherever
possible, per the requirement that response field names match the existing
engine result dataclasses.

NOTE: this module requires `pydantic` to be installed. It is not exercised by
the core test suite (tests.test_phase7_pipeline), which deliberately has no
framework dependency — see tests/test_phase7_api.py for the FastAPI-dependent
tests, which are UNVERIFIED in this sandbox (no network to install pydantic).
"""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator

from recoverx.models.customer import ALLOWED_SEGMENTS
from recoverx.models.transaction import ALLOWED_PAYMENT_METHODS, ALLOWED_STATUSES


class CustomerRequest(BaseModel):
    customer_id: str = Field(..., min_length=1)
    segment: str = "unknown"
    past_payment_count: Optional[int] = None  # informational only; not required to match successes+failures
    past_success_count: int = Field(0, ge=0)
    past_failure_count: int = Field(0, ge=0)
    opted_out: bool = False

    @field_validator("segment")
    @classmethod
    def validate_segment(cls, v: str) -> str:
        if v not in ALLOWED_SEGMENTS:
            raise ValueError(f"segment must be one of {sorted(ALLOWED_SEGMENTS)}")
        return v


class TransactionRequest(BaseModel):
    transaction_id: str = Field(..., min_length=1)
    customer_id: str = Field(..., min_length=1)
    amount: float = Field(..., gt=0)
    currency: str = "INR"
    payment_method: str
    status: str
    failure_reason: Optional[str] = None
    retry_count: int = Field(0, ge=0)

    @field_validator("payment_method")
    @classmethod
    def validate_payment_method(cls, v: str) -> str:
        if v not in ALLOWED_PAYMENT_METHODS:
            raise ValueError(f"payment_method must be one of {sorted(ALLOWED_PAYMENT_METHODS)}")
        return v

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        if v not in ALLOWED_STATUSES:
            raise ValueError(f"status must be one of {sorted(ALLOWED_STATUSES)}")
        return v


class RecoveryAnalyzeRequest(BaseModel):
    customer: CustomerRequest
    transaction: TransactionRequest

    @field_validator("transaction")
    @classmethod
    def validate_customer_match(cls, transaction: TransactionRequest, info) -> TransactionRequest:
        customer = info.data.get("customer")
        if customer is not None and transaction.customer_id != customer.customer_id:
            raise ValueError(
                f"transaction.customer_id ({transaction.customer_id!r}) does not match "
                f"customer.customer_id ({customer.customer_id!r})"
            )
        return transaction


# --- Response schemas: field names mirror the engine dataclasses ---

class RiskAssessmentResponse(BaseModel):
    transaction_id: str
    risk_score: int
    risk_level: str
    revenue_at_risk: float
    reasons: list[str]


class DiagnosisResultResponse(BaseModel):
    transaction_id: str
    root_cause: str
    confidence: float
    evidence: list[str]
    eligible_for_recovery: bool
    explanation: str


class ActionEstimateResponse(BaseModel):
    action: str
    recovery_probability: float
    expected_recovery: float
    intervention_cost: float
    expected_net_recovery: float


class DecisionResultResponse(BaseModel):
    transaction_id: str
    recommended_action: str
    recovery_probability: float
    expected_recovery: float
    intervention_cost: float
    expected_net_recovery: float
    confidence: float
    reason: str
    alternatives: list[ActionEstimateResponse]


class PolicyDecisionResponse(BaseModel):
    transaction_id: str
    decision: str
    requested_action: str
    final_action: str
    allowed: bool
    policy_reasons: list[str]
    blocked_rules: list[str]
    modified: bool
    escalation_required: bool


class SimulationResultResponse(BaseModel):
    simulation_id: str
    transaction_id: str
    action: str
    status: str
    success: bool
    simulated_recovery_amount: float
    simulated_cost: float
    message: str
    details: dict
    timestamp: str


class RecoveryAnalyzeResponse(BaseModel):
    transaction_id: str
    risk: RiskAssessmentResponse
    diagnosis: DiagnosisResultResponse
    decision: DecisionResultResponse
    policy: PolicyDecisionResponse
    simulation: SimulationResultResponse


class HealthResponse(BaseModel):
    status: str
    service: str


# --- Phase 8 addition: checkout abandonment ---

class CheckoutRequest(BaseModel):
    checkout_id: str = Field(..., min_length=1)
    customer_id: str = Field(..., min_length=1)
    amount: float = Field(..., gt=0)
    currency: str = "INR"
    transaction_id: Optional[str] = None
    checkout_started_at: datetime
    last_activity_at: datetime
    payment_attempted: bool = False
    payment_status: Optional[str] = None  # None | "success" | "failed"
    previous_recovery_attempts: int = Field(0, ge=0)

    @field_validator("payment_status")
    @classmethod
    def validate_payment_status(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in {"success", "failed"}:
            raise ValueError("payment_status must be 'success', 'failed', or omitted")
        return v


class CheckoutAbandonmentRequest(BaseModel):
    customer: Optional[CustomerRequest] = None
    checkout: CheckoutRequest
    # Optional explicit reference time for deterministic testing; defaults to
    # "now" (server time) if omitted, exactly like run_checkout_abandonment_pipeline().
    reference_time: Optional[datetime] = None

    @field_validator("checkout")
    @classmethod
    def validate_customer_match(cls, checkout: CheckoutRequest, info) -> CheckoutRequest:
        customer = info.data.get("customer")
        if customer is not None and checkout.customer_id != customer.customer_id:
            raise ValueError(
                f"checkout.customer_id ({checkout.customer_id!r}) does not match "
                f"customer.customer_id ({customer.customer_id!r})"
            )
        return checkout


class AbandonmentAssessmentResponse(BaseModel):
    checkout_id: str
    is_abandoned: bool
    abandonment_reason: Optional[str]
    abandonment_age_minutes: float
    amount_at_risk: float
    explanation: str
    evidence: list[str]


class CheckoutAbandonmentResponse(BaseModel):
    checkout_id: str
    abandonment: AbandonmentAssessmentResponse
    # None when the checkout was not an active recovery opportunity — no
    # engine ran, so there is nothing further to report.
    risk: Optional[RiskAssessmentResponse] = None
    diagnosis: Optional[DiagnosisResultResponse] = None
    decision: Optional[DecisionResultResponse] = None
    policy: Optional[PolicyDecisionResponse] = None
    simulation: Optional[SimulationResultResponse] = None


# --- Phase 10 addition: human approval ---

class ApprovalRequest(BaseModel):
    approver: str = Field(..., min_length=1)
    approved: bool
    reason: Optional[str] = None


class PendingApprovalResponse(BaseModel):
    transaction_id: str
    requested_action: str
    escalation_reasons: list[str]
    risk_level: str
    revenue_at_risk: float
