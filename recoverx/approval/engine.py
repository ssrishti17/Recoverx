"""
Human Approval Engine.

Answers: "The Policy Engine escalated this case for human review — what
happens once a human actually approves or rejects it?"

    PipelineResult (with policy.escalation_required == True)
    + Transaction + Customer + HumanApprovalDecision
                    |
            apply_human_approval()
                    |
            PipelineResult (updated policy + simulation only)

CRITICAL DESIGN POINT: this module does NOT modify the Policy Engine or the
Simulator, and does not duplicate their logic. A human approval is modeled as
a *new* PolicyDecision — the human's judgment standing in for the automated
one — which is then run through the exact same, unmodified simulate()
function every other pipeline path uses. This preserves the "simulator only
ever acts on a PolicyDecision" invariant with zero changes to Phases 1-9.

Scope, by design: only cases where policy.escalation_required is True are
eligible. Cases the Policy Engine BLOCKed (opt-out, retry-limit, terminal,
invalid-action) are hard safety rules, not judgment calls, and are NOT
overridable through this workflow — attempting to approve/reject one raises
ValueError rather than silently allowing a safety bypass.
"""
from typing import Optional

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.policy.engine import PolicyDecision, ALLOW, BLOCK
from recoverx.decision.engine import DO_NOT_CONTACT
from recoverx.simulator.simulator import simulate
from recoverx.approval.models import HumanApprovalDecision

# Distinguishes a human rejection from an automated policy block in
# PolicyDecision.blocked_rules, for anyone inspecting the audit trail later.
HUMAN_REJECTED = "HUMAN_REJECTED"


def _reason_line(approval: HumanApprovalDecision, verb: str) -> str:
    base = f"{verb} by {approval.approver}"
    return f"{base}: {approval.reason}" if approval.reason else base


def apply_human_approval(pipeline_result, transaction: Transaction, customer: Optional[Customer], approval: HumanApprovalDecision):
    """
    Apply a human's approve/reject decision to a previously-escalated
    PipelineResult, returning a NEW PipelineResult with updated policy and
    simulation stages (risk/diagnosis/decision are unchanged — the human is
    reviewing the recommendation, not re-diagnosing the transaction).

    Raises ValueError if the given pipeline_result was not actually escalated
    for human approval — this is not a general-purpose "override policy"
    backdoor.
    """
    # Local import avoids a circular import (api.pipeline -> approval.engine
    # would otherwise import api.pipeline -> approval.engine).
    from recoverx.api.pipeline import PipelineResult

    if not pipeline_result.policy.escalation_required:
        raise ValueError(
            "This case was not escalated for human approval "
            f"(policy.decision={pipeline_result.policy.decision!r}); nothing to approve or reject."
        )

    if approval.approved:
        new_policy = PolicyDecision(
            transaction_id=pipeline_result.policy.transaction_id,
            decision=ALLOW,
            requested_action=pipeline_result.policy.requested_action,
            # The ORIGINAL Decision Engine recommendation, now human-approved
            # — this is what "approve" means: proceed with what was recommended.
            final_action=pipeline_result.decision.recommended_action,
            allowed=True,
            policy_reasons=[_reason_line(approval, "Manually approved")],
            blocked_rules=[],
            modified=False,
            escalation_required=False,
        )
    else:
        new_policy = PolicyDecision(
            transaction_id=pipeline_result.policy.transaction_id,
            decision=BLOCK,
            requested_action=pipeline_result.policy.requested_action,
            final_action=DO_NOT_CONTACT,
            allowed=False,
            policy_reasons=[_reason_line(approval, "Rejected")],
            blocked_rules=[HUMAN_REJECTED],
            modified=False,
            escalation_required=False,
        )

    new_simulation = simulate(new_policy, transaction, customer, pipeline_result.decision)

    return PipelineResult(
        transaction_id=pipeline_result.transaction_id,
        risk=pipeline_result.risk,
        diagnosis=pipeline_result.diagnosis,
        decision=pipeline_result.decision,
        policy=new_policy,
        simulation=new_simulation,
    )
