"""
Explicit Agent Guardrails & Stopping Rules (Phase 15, Part 3).

Answers: "Given what the (deterministic) Policy Engine already decided, are
there any additional, merchant-configurable safety limits that should stop
this action?" — and, separately, renders EVERY one of the nine stopping
rules the spec lists as a named, visible, pass/fail check.

    RiskAssessment + DiagnosisResult + DecisionResult + PolicyDecision
    + MerchantRecoveryPolicy
                            |
                    evaluate_guardrails()
                            |
                      GuardrailResult

ARCHITECTURAL INVARIANT (do not violate this): this module can only NARROW
what the Policy Engine (Phase 5, unmodified) already allowed — it never
grants permission the Policy Engine withheld. Concretely:

  - If `policy.allowed` is False (BLOCK or ESCALATE), this module adopts
    `policy.final_action`/`policy.allowed` exactly as given. It does not
    retry, second-guess, or override a hard safety block.
  - If `policy.allowed` is True (ALLOW or MODIFY), this module may further
    restrict the action (rules 3/4/5/6/7/9 below) but can never turn a
    BLOCKed/ESCALATEd action back into something that runs.

This is what makes "the policy engine must always override the AI
recommendation" true even with a second, merchant-configurable layer on top:
Policy is still the sole source of *permission*; guardrails only ever take
permission away, never grant it.

The nine stopping rules from the spec, and where each is actually enforced:

  1. Payment already succeeded         -> Policy Engine (ALREADY_SUCCESSFUL) + surfaced here
  2. Customer opted out of contact     -> Policy Engine (OPT_OUT_PROTECTION) + surfaced here
  3. Maximum retry count reached       -> Policy Engine (MAX_AUTOMATED_RETRIES) + surfaced here
  4. Failure permanent/non-recoverable -> NEW, this module (no aggressive retry on a
                                           structurally non-retryable root cause)
  5. Recovery probability below threshold -> NEW, this module (merchant-configurable)
  6. Expected recovery value below minimum -> NEW, this module (merchant-configurable)
  7. Action not allowed by policy      -> Policy Engine (any BLOCK) + surfaced here
  8. Required information missing/invalid -> Policy Engine (INVALID_ACTION) + surfaced here
  9. Same action already attempted beyond its limit -> Policy Engine (MAX_CONTACT_ATTEMPTS) + surfaced here

Rules 1/2/3/7/8/9 are NOT reimplemented here — that would duplicate the
Policy Engine's own logic, which the spec explicitly forbids ("do not
introduce unnecessary complexity" / "avoid unnecessary rewrites"). This
module reads the Policy Engine's own `blocked_rules`/`allowed`/`final_action`
to build human-readable checklist entries for rules 1/2/3/7/8/9, and adds
genuinely new logic only for rules 4/5/6 plus the two merchant-configurable
toggles (`allowed_actions`, `automatic_action_enabled`) from Part 4.
"""
from typing import Optional

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.diagnosis.engine import (
    DiagnosisResult,
    EXPIRED_PAYMENT_METHOD,
    INVALID_PAYMENT_DETAILS,
)
from recoverx.decision.engine import (
    DecisionResult,
    RETRY_PAYMENT,
    WAIT_AND_RETRY,
    ESCALATE_TO_HUMAN,
    DO_NOT_CONTACT,
    NO_ACTION,
)
from recoverx.policy.engine import PolicyDecision
from recoverx.guardrails.models import (
    GuardrailCheck,
    GuardrailResult,
    MerchantRecoveryPolicy,
    DEFAULT_MERCHANT_POLICY,
)

# Root causes where retrying the SAME payment again is structurally
# pointless (the money didn't fail to charge because of a transient glitch —
# it failed because the payment method/details themselves are bad). The
# Decision Engine (Phase 4) already gives RETRY_PAYMENT a low probability for
# these causes, so it rarely wins on expected value anyway — this rule is
# the explicit, visible safety net for the rare case where it still does.
PERMANENT_FAILURE_ROOT_CAUSES = {EXPIRED_PAYMENT_METHOD, INVALID_PAYMENT_DETAILS}

# Actions that never represent an automated recovery attempt or customer
# contact — always safe regardless of probability/value thresholds.
ALWAYS_SAFE_ACTIONS = {ESCALATE_TO_HUMAN, DO_NOT_CONTACT, NO_ACTION}

# Maps a Policy Engine `blocked_rules` entry to the guardrail-facing stop
# reason vocabulary used throughout the Phase 15 API/audit trail.
_POLICY_BLOCK_TO_STOP_REASON = {
    "ALREADY_SUCCESSFUL": "PAYMENT_ALREADY_SUCCEEDED",
    "OPT_OUT_PROTECTION": "CUSTOMER_OPTED_OUT",
    "MAX_AUTOMATED_RETRIES": "MAX_RETRY_COUNT_REACHED",
    "MAX_CONTACT_ATTEMPTS": "CONTACT_ATTEMPT_LIMIT_REACHED",
    "INVALID_ACTION": "REQUIRED_INFORMATION_MISSING_OR_INVALID",
}


def _policy_derived_stop_reason(policy: PolicyDecision, customer: Optional[Customer]) -> Optional[str]:
    if policy.blocked_rules:
        return _POLICY_BLOCK_TO_STOP_REASON.get(policy.blocked_rules[0], policy.blocked_rules[0])
    if policy.final_action == DO_NOT_CONTACT and customer is not None and customer.opted_out:
        return "CUSTOMER_OPTED_OUT"
    if policy.final_action == NO_ACTION:
        return "PAYMENT_ALREADY_SUCCEEDED"
    if policy.decision == "ESCALATE":
        return "ESCALATED_FOR_HUMAN_REVIEW"
    return None


def evaluate_guardrails(
    transaction: Transaction,
    diagnosis: DiagnosisResult,
    decision: DecisionResult,
    policy: PolicyDecision,
    customer: Optional[Customer] = None,
    merchant_policy: MerchantRecoveryPolicy = DEFAULT_MERCHANT_POLICY,
) -> GuardrailResult:
    """
    Evaluate the nine stopping rules and return a full, auditable
    `GuardrailResult`. Never mutates any input. Never calls the Simulator.
    """
    checks: list[GuardrailCheck] = []

    def add(rule: str, passed: bool, message: str) -> None:
        checks.append(GuardrailCheck(rule=rule, passed=passed, message=message))

    # --- Rules already enforced by the Policy Engine: surfaced, not redone ---
    add(
        "PAYMENT_NOT_ALREADY_SUCCEEDED",
        transaction.status != "success",
        "Transaction has not already succeeded."
        if transaction.status != "success"
        else "Transaction already succeeded; no recovery action is needed.",
    )
    opted_out = customer is not None and customer.opted_out
    add(
        "CUSTOMER_NOT_OPTED_OUT",
        not opted_out,
        "Customer has not opted out of contact." if not opted_out else "Customer has opted out of contact.",
    )
    add(
        "RETRY_COUNT_WITHIN_LIMIT",
        transaction.retry_count < merchant_policy.max_retries,
        f"Retry count ({transaction.retry_count}) is within the limit ({merchant_policy.max_retries})."
        if transaction.retry_count < merchant_policy.max_retries
        else f"Retry count ({transaction.retry_count}) is at or beyond the limit ({merchant_policy.max_retries}).",
    )
    add(
        "ACTION_ALLOWED_BY_POLICY",
        policy.allowed,
        f"'{policy.final_action}' passed all deterministic policy checks."
        if policy.allowed
        else f"Policy blocked or escalated this action: {'; '.join(policy.policy_reasons) or 'see policy_reasons'}",
    )
    add(
        "REQUIRED_INFORMATION_VALID",
        "INVALID_ACTION" not in policy.blocked_rules,
        "Decision-recommended action is a recognized, valid action."
        if "INVALID_ACTION" not in policy.blocked_rules
        else "Decision-recommended action was not a recognized action.",
    )
    add(
        "WITHIN_CONTACT_ATTEMPT_LIMIT",
        "MAX_CONTACT_ATTEMPTS" not in policy.blocked_rules,
        "Customer contact-attempt frequency is within policy limits."
        if "MAX_CONTACT_ATTEMPTS" not in policy.blocked_rules
        else "Customer has already been contacted at or beyond the policy limit.",
    )

    # --- Start from what Policy already decided; guardrails only narrow it ---
    current_action = policy.final_action
    current_allowed = policy.allowed
    new_stop_reason: Optional[str] = None
    narrowed = False

    is_permanent_aggressive_retry = (
        diagnosis.root_cause in PERMANENT_FAILURE_ROOT_CAUSES
        and current_action in (RETRY_PAYMENT, WAIT_AND_RETRY)
    )
    add(
        "FAILURE_NOT_PERMANENT_FOR_RETRY",
        not is_permanent_aggressive_retry,
        f"Root cause ({diagnosis.root_cause}) does not preclude retrying this action."
        if not is_permanent_aggressive_retry
        else f"Root cause ({diagnosis.root_cause}) is structurally non-retryable; "
        f"an aggressive retry ('{current_action}') is not appropriate.",
    )

    is_attempt_action = current_action not in ALWAYS_SAFE_ACTIONS
    probability_ok = (not is_attempt_action) or decision.recovery_probability >= merchant_policy.min_recovery_probability
    add(
        "RECOVERY_PROBABILITY_ABOVE_THRESHOLD",
        probability_ok,
        f"Recovery probability ({decision.recovery_probability:.0%}) is above the "
        f"configured minimum ({merchant_policy.min_recovery_probability:.0%})."
        if probability_ok
        else f"Recovery probability ({decision.recovery_probability:.0%}) is below the "
        f"configured minimum ({merchant_policy.min_recovery_probability:.0%}).",
    )

    value_ok = (
        (not is_attempt_action)
        or decision.expected_net_recovery >= merchant_policy.min_expected_recovery_value
    )
    add(
        "EXPECTED_VALUE_ABOVE_MINIMUM",
        value_ok,
        f"Expected net recovery (₹{decision.expected_net_recovery:,.2f}) is at or above the "
        f"configured minimum (₹{merchant_policy.min_expected_recovery_value:,.2f})."
        if value_ok
        else f"Expected net recovery (₹{decision.expected_net_recovery:,.2f}) is below the "
        f"configured minimum (₹{merchant_policy.min_expected_recovery_value:,.2f}).",
    )

    action_in_allow_list = current_action in merchant_policy.allowed_actions
    add(
        "ACTION_PERMITTED_BY_MERCHANT_POLICY",
        action_in_allow_list,
        f"'{current_action}' is in this merchant's list of permitted actions."
        if action_in_allow_list
        else f"'{current_action}' is not in this merchant's list of permitted actions.",
    )

    automation_ok = merchant_policy.automatic_action_enabled or current_action in ALWAYS_SAFE_ACTIONS
    add(
        "AUTOMATIC_ACTION_ENABLED",
        automation_ok,
        "Automated action execution is enabled for this merchant."
        if automation_ok
        else "This merchant has disabled fully automatic action execution; human review is required.",
    )

    if current_allowed:
        if not automation_ok:
            current_action, current_allowed = ESCALATE_TO_HUMAN, False
            new_stop_reason, narrowed = "AUTOMATIC_ACTION_DISABLED", True
        elif not action_in_allow_list:
            current_action, current_allowed = DO_NOT_CONTACT, False
            new_stop_reason, narrowed = "ACTION_NOT_PERMITTED_BY_MERCHANT_POLICY", True
        elif is_permanent_aggressive_retry:
            current_action, current_allowed = DO_NOT_CONTACT, False
            new_stop_reason, narrowed = "PERMANENT_FAILURE_NO_AGGRESSIVE_RETRY", True
        elif not probability_ok:
            current_action, current_allowed = DO_NOT_CONTACT, False
            new_stop_reason, narrowed = "RECOVERY_PROBABILITY_BELOW_THRESHOLD", True
        elif not value_ok:
            current_action, current_allowed = DO_NOT_CONTACT, False
            new_stop_reason, narrowed = "EXPECTED_VALUE_BELOW_MINIMUM", True

    stopped = (not current_allowed) or (current_action in (DO_NOT_CONTACT, NO_ACTION))
    stop_reason = new_stop_reason if new_stop_reason else (
        _policy_derived_stop_reason(policy, customer) if stopped else None
    )

    return GuardrailResult(
        transaction_id=transaction.transaction_id,
        checks=checks,
        stopped=stopped,
        stop_reason=stop_reason,
        final_action=current_action,
        allowed=current_allowed,
        narrowed=narrowed,
    )
