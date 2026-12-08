"""Pydantic schemas for the what-if endpoint. Reuses CustomerRequest/
TransactionRequest from schemas/recovery.py rather than redefining them —
the request shape is identical to /recovery/analyze's."""
from pydantic import BaseModel, field_validator

from recoverx.api.schemas.recovery import CustomerRequest, TransactionRequest


class WhatIfRequest(BaseModel):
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


class WhatIfOptionResponse(BaseModel):
    action: str
    recovery_probability: float
    expected_recovery: float
    intervention_cost: float
    expected_net_recovery: float
    policy_decision: str
    policy_allowed: bool
    policy_final_action: str
    policy_reasons: list[str]


class WhatIfResponse(BaseModel):
    transaction_id: str
    options: list[WhatIfOptionResponse]
