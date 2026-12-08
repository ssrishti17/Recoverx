"""
What-If Simulator API route.

Thin, same discipline as every other route in this project: constructs
domain models, calls ONLY recoverx.whatif.engine.compare_strategies(), and
maps the result to a response schema. No strategy-comparison logic lives
here.
"""
from fastapi import APIRouter, HTTPException

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.whatif.engine import compare_strategies
from recoverx.api.schemas.whatif import WhatIfRequest, WhatIfResponse, WhatIfOptionResponse

router = APIRouter(prefix="/api/v1", tags=["what-if"])


@router.post("/recovery/what-if", response_model=WhatIfResponse)
def what_if(request: WhatIfRequest) -> WhatIfResponse:
    """
    Compare recovery strategies for a hypothetical transaction. Read-only —
    never executes or simulates any action, and never stores anything (this
    is deliberately not persisted to the same store /recovery/analyze uses,
    since a what-if run isn't a real analyzed case).
    """
    try:
        customer = Customer(
            customer_id=request.customer.customer_id,
            segment=request.customer.segment,
            previous_successes=request.customer.past_success_count,
            previous_failures=request.customer.past_failure_count,
            opted_out=request.customer.opted_out,
        )
        transaction = Transaction(
            transaction_id=request.transaction.transaction_id,
            customer_id=request.transaction.customer_id,
            amount=request.transaction.amount,
            currency=request.transaction.currency,
            payment_method=request.transaction.payment_method,
            status=request.transaction.status,
            failure_reason=request.transaction.failure_reason,
            retry_count=request.transaction.retry_count,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    options = compare_strategies(transaction, customer)

    return WhatIfResponse(
        transaction_id=transaction.transaction_id,
        options=[
            WhatIfOptionResponse(
                action=o.action,
                recovery_probability=o.recovery_probability,
                expected_recovery=o.expected_recovery,
                intervention_cost=o.intervention_cost,
                expected_net_recovery=o.expected_net_recovery,
                policy_decision=o.policy_decision,
                policy_allowed=o.policy_allowed,
                policy_final_action=o.policy_final_action,
                policy_reasons=o.policy_reasons,
            )
            for o in options
        ],
    )
