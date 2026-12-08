"""
Policy & Safety Engine.

Answers: "Are we ALLOWED to do what the Decision Engine recommended?"

    Transaction + Customer + RiskAssessment + DiagnosisResult + DecisionResult
                            |
                      Policy Engine
                            |
                      PolicyDecision
                            |
                ALLOW / BLOCK / MODIFY / ESCALATE

This is the safety gate between "we want to do this" (Decision Engine, Phase 4)
and "we are allowed to do this" (this module). It does NOT execute anything —
no HTTP calls, no payment provider calls, no messages sent, no database writes.
Execution is Phase 6's job, not this one.

`allowed = True` means the (possibly modified) final_action has passed every
safety rule below — it is NOT simply a copy of "the Decision Engine recommended
something." A recommendation can be economically optimal and still be BLOCKED
or ESCALATEd here.

This module also does NOT recalculate expected value. It evaluates safety and
permission only, using the numbers the Decision Engine already computed.
"""
from dataclasses import dataclass, field
from typing import Optional

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.risk_engine.engine import RiskAssessment
from recoverx.diagnosis.engine import DiagnosisResult, NO_ACTIVE_FAILURE
from recoverx.decision.engine import (
    DecisionResult,
    RETRY_PAYMENT,
    WAIT_AND_RETRY,
    SEND_PAYMENT_LINK,
    SEND_REMINDER,
    OFFER_LIMITED_INCENTIVE,
    ESCALATE_TO_HUMAN,
    DO_NOT_CONTACT,
    NO_ACTION,
    ALL_ACTIONS,
)

# ---------------------------------------------------------------------------
# Configuration. All thresholds live here, named and documented, per the
# requirement that policy thresholds never be scattered as magic numbers.
# ---------------------------------------------------------------------------
MAX_AUTOMATED_RETRIES = 3
HIGH_VALUE_THRESHOLD = 50_000.0
LOW_CONFIDENCE_THRESHOLD = 0.5
MAX_INCENTIVE_PERCENT = 0.05  # 5% of transaction amount
# Added in Phase 8 (checkout abandonment): caps how many times a customer-
# contact action may be attempted for the same transaction/checkout before
# further automated contact is blocked. Phase 5 only ever throttled
# RETRY_PAYMENT (a silent gateway attempt); it had no frequency limit on
# actually messaging the customer, which is the anti-spam gap the checkout
# abandonment workflow needs closed. Reuses transaction.retry_count as the
# "prior attempt count" — for a synthesized checkout-abandonment transaction
# this is populated from CheckoutSession.previous_recovery_attempts. This
# rule applies to any pipeline run, not just checkout abandonment, which is
# intentional: repeated automated contact is unsafe regardless of workflow.
MAX_CONTACT_ATTEMPTS = 2

# Actions that directly message/contact the customer. RETRY_PAYMENT and
# WAIT_AND_RETRY are silent gateway attempts with no customer-facing message,
# so opt-out protection does not apply to them; ESCALATE_TO_HUMAN routes to a
# human reviewer rather than contacting the customer automatically, so it is
# also excluded. This distinction is a documented product decision, not a
# legal one — see Rule 1 below.
CUSTOMER_CONTACT_ACTIONS = {SEND_PAYMENT_LINK, SEND_REMINDER, OFFER_LIMITED_INCENTIVE}

# Actions considered "automated high-impact" for the purposes of the
# high-value rule — anything that would take action without a human already
# in the loop. ESCALATE_TO_HUMAN, DO_NOT_CONTACT, and NO_ACTION are excluded
# because they either already involve a human or take no action at all.
AUTOMATED_HIGH_IMPACT_ACTIONS = {
    RETRY_PAYMENT,
    WAIT_AND_RETRY,
    SEND_PAYMENT_LINK,
    SEND_REMINDER,
    OFFER_LIMITED_INCENTIVE,
}

# Decision categories.
ALLOW = "ALLOW"
BLOCK = "BLOCK"
MODIFY = "MODIFY"
ESCALATE = "ESCALATE"


@dataclass
class PolicyDecision:
    transaction_id: str
    decision: str  # ALLOW | BLOCK | MODIFY | ESCALATE
    requested_action: str
    final_action: str
    allowed: bool
    policy_reasons: list[str] = field(default_factory=list)
    blocked_rules: list[str] = field(default_factory=list)
    modified: bool = False
    escalation_required: bool = False


def _result(
    transaction_id: str,
    decision: str,
    requested_action: str,
    final_action: str,
    allowed: bool,
    reasons: list[str],
    blocked_rules: Optional[list[str]] = None,
    modified: bool = False,
) -> PolicyDecision:
    return PolicyDecision(
        transaction_id=transaction_id,
        decision=decision,
        requested_action=requested_action,
        final_action=final_action,
        allowed=allowed,
        policy_reasons=reasons,
        blocked_rules=blocked_rules or [],
        modified=modified,
        escalation_required=(decision == ESCALATE),
    )


def evaluate_policy(
    transaction: Transaction,
    decision: DecisionResult,
    customer: Optional[Customer] = None,
    diagnosis: Optional[DiagnosisResult] = None,
    risk_assessment: Optional[RiskAssessment] = None,
) -> PolicyDecision:
    """
    Evaluate whether `decision.recommended_action` is permitted, and return the
    final, policy-approved action to actually carry forward. Never mutates any
    of its inputs. Never executes anything.

    Evaluation order (safety rules always take precedence over the Decision
    Engine's economic ranking — a rule earlier in this list wins regardless of
    how good the recommendation's expected net recovery looked):

      1. Invalid/unsupported requested action
      2. Terminal case (already successful / no active failure)
      3. Opt-out protection (customer-contact actions only)
      4. Contact-attempt frequency limit (Phase 8 addition — customer-contact
         actions only, independent of opt-out)
      5. Retry limit
      6. High-value protection
      7. Low-confidence protection
      8. Incentive limit
      9. ALLOW (nothing else applied)
    """
    requested_action = decision.recommended_action
    txn_id = transaction.transaction_id

    # --- Rule 9: invalid/unsupported action -> BLOCK safely, never crash ---
    if requested_action not in ALL_ACTIONS:
        return _result(
            txn_id, BLOCK, requested_action, ESCALATE_TO_HUMAN, False,
            reasons=[
                f"'{requested_action}' is not a supported action; escalating to a "
                f"human reviewer rather than executing an unrecognized action."
            ],
            blocked_rules=["INVALID_ACTION"],
        )

    # --- Rule 6 & 10: terminal case (already successful / no active failure) ---
    is_terminal = transaction.status == "success" or (
        diagnosis is not None and diagnosis.root_cause == NO_ACTIVE_FAILURE
    )
    if is_terminal:
        if requested_action == NO_ACTION:
            return _result(
                txn_id, ALLOW, requested_action, NO_ACTION, True,
                reasons=["Transaction already succeeded; no recovery action is needed."],
            )
        return _result(
            txn_id, BLOCK, requested_action, NO_ACTION, False,
            reasons=[
                "Transaction is already successful/terminal; no new recovery activity "
                "may be started regardless of what was recommended."
            ],
            blocked_rules=["ALREADY_SUCCESSFUL"],
        )

    # --- Rule 1: opt-out protection ---
    if customer is not None and customer.opted_out:
        if requested_action in CUSTOMER_CONTACT_ACTIONS:
            return _result(
                txn_id, BLOCK, requested_action, DO_NOT_CONTACT, False,
                reasons=[
                    f"Customer has opted out of contact; '{requested_action}' would "
                    f"contact the customer directly and is not permitted."
                ],
                blocked_rules=["OPT_OUT_PROTECTION"],
            )
        if requested_action == DO_NOT_CONTACT:
            return _result(
                txn_id, ALLOW, requested_action, DO_NOT_CONTACT, True,
                reasons=["Customer has opted out; DO_NOT_CONTACT is preserved as recommended."],
            )
        # RETRY_PAYMENT / WAIT_AND_RETRY / ESCALATE_TO_HUMAN / NO_ACTION are not
        # customer-facing contact, so opt-out does not block them here — they
        # fall through to the remaining rules below.

    # --- Rule (Phase 8): contact-attempt frequency limit ---
    if requested_action in CUSTOMER_CONTACT_ACTIONS and transaction.retry_count >= MAX_CONTACT_ATTEMPTS:
        return _result(
            txn_id, BLOCK, requested_action, DO_NOT_CONTACT, False,
            reasons=[
                f"Customer has already been contacted {transaction.retry_count} time(s) for "
                f"this transaction, at or above the policy limit of {MAX_CONTACT_ATTEMPTS}; "
                f"further automated contact is not permitted."
            ],
            blocked_rules=["MAX_CONTACT_ATTEMPTS"],
        )

    # --- Rule 2: retry limit ---
    if requested_action == RETRY_PAYMENT and transaction.retry_count >= MAX_AUTOMATED_RETRIES:
        return _result(
            txn_id, BLOCK, requested_action, ESCALATE_TO_HUMAN, False,
            reasons=[
                f"Automated retry limit of {MAX_AUTOMATED_RETRIES} has been reached "
                f"(retry_count={transaction.retry_count}); escalating to a human "
                f"reviewer instead of retrying again automatically."
            ],
            blocked_rules=["MAX_AUTOMATED_RETRIES"],
        )

    # --- Rule 3: high-value transactions require escalation for automated actions ---
    if transaction.amount >= HIGH_VALUE_THRESHOLD and requested_action in AUTOMATED_HIGH_IMPACT_ACTIONS:
        return _result(
            txn_id, ESCALATE, requested_action, ESCALATE_TO_HUMAN, False,
            reasons=[
                f"Transaction amount (₹{transaction.amount:,.0f}) is at or above the "
                f"high-value threshold (₹{HIGH_VALUE_THRESHOLD:,.0f}); automated "
                f"'{requested_action}' requires human approval instead."
            ],
        )

    # --- Rule 5: low decision confidence requires escalation ---
    if decision.confidence < LOW_CONFIDENCE_THRESHOLD and requested_action not in {
        ESCALATE_TO_HUMAN, DO_NOT_CONTACT, NO_ACTION
    }:
        return _result(
            txn_id, ESCALATE, requested_action, ESCALATE_TO_HUMAN, False,
            reasons=[
                f"Decision confidence ({decision.confidence}) is below the "
                f"{LOW_CONFIDENCE_THRESHOLD} threshold required for automated "
                f"execution; escalating to a human reviewer."
            ],
        )

    # --- Rule 4: incentive cap ---
    if requested_action == OFFER_LIMITED_INCENTIVE:
        incentive_percent = decision.intervention_cost / transaction.amount if transaction.amount else 0.0
        if incentive_percent > MAX_INCENTIVE_PERCENT:
            return _result(
                txn_id, MODIFY, requested_action, OFFER_LIMITED_INCENTIVE, True,
                reasons=[
                    f"Requested incentive ({incentive_percent:.1%}) exceeds the policy "
                    f"maximum ({MAX_INCENTIVE_PERCENT:.0%}); capped to the policy maximum "
                    f"before this action may proceed."
                ],
                modified=True,
            )

    # --- Rule 7: DO_NOT_CONTACT is always preserved, never overridden ---
    if requested_action == DO_NOT_CONTACT:
        return _result(
            txn_id, ALLOW, requested_action, DO_NOT_CONTACT, True,
            reasons=["DO_NOT_CONTACT is preserved as recommended; no contact will be made."],
        )

    # --- Nothing blocked it: ALLOW as recommended ---
    return _result(
        txn_id, ALLOW, requested_action, requested_action, True,
        reasons=[f"'{requested_action}' passed all policy checks and is permitted."],
    )
