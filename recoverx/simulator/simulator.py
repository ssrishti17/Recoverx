"""
Recovery Action Simulator.

Answers: "What would happen if the policy-approved recovery action were
executed?" — entirely offline, entirely simulated. No real payment gateway,
bank, email, SMS, or ticketing system is ever contacted.

    PolicyDecision + Transaction + Customer (+ DecisionResult)
                            |
                        simulate()
                            |
                      SimulationResult

CRITICAL SAFETY RULE: this module accepts a PolicyDecision, not a raw
DecisionResult, and always acts on `policy_decision.final_action` — never on
`decision.recommended_action`. This is what prevents Phase 6 from bypassing
Phase 5: even if a DecisionResult is passed in (for cost/probability context),
it is never treated as authoritative for *which* action runs.

Every result produced here is a SIMULATION. Nothing here should ever be read
as "₹X was recovered" — only as "the simulation indicates ₹X would be
recovered." Every message string says so explicitly.
"""
import hashlib
from dataclasses import dataclass, field
from typing import Optional

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.utils.validation import utc_now_iso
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
    FIXED_INTERVENTION_COSTS,
)
from recoverx.policy.engine import PolicyDecision, MAX_INCENTIVE_PERCENT

# ---------------------------------------------------------------------------
# Simulation statuses. Kept consistent with the rest of the project's
# terminology (SUCCESS/FAILED already used elsewhere; SKIPPED/BLOCKED are
# specific to the simulator's job of not acting on disallowed actions).
# ---------------------------------------------------------------------------
SUCCESS = "SUCCESS"
FAILED = "FAILED"
SKIPPED = "SKIPPED"
BLOCKED = "BLOCKED"

# Actions that represent an actual attempt to recover money or contact the
# customer. These are the only actions that (a) require policy_decision.allowed
# to be True before anything is simulated, and (b) are capable of producing a
# nonzero simulated_recovery_amount.
RECOVERY_ATTEMPT_ACTIONS = {
    RETRY_PAYMENT,
    WAIT_AND_RETRY,
    SEND_PAYMENT_LINK,
    SEND_REMINDER,
    OFFER_LIMITED_INCENTIVE,
}
# Only these two represent an actual payment attempt whose outcome we can
# deterministically simulate as recovered money. The others (link/reminder/
# incentive) simulate only the *sending* of the intervention — whether the
# customer subsequently pays is a downstream event out of this phase's scope.
PAYMENT_ATTEMPT_ACTIONS = {RETRY_PAYMENT, WAIT_AND_RETRY}

# Actions that never require policy approval to "run" because they perform no
# recovery attempt and touch no money: they are always safe to simulate.
ALWAYS_SAFE_ACTIONS = {ESCALATE_TO_HUMAN, DO_NOT_CONTACT, NO_ACTION}

# Above this many prior retries, we don't even bother pretending a further
# automated retry would succeed — mirrors the "don't blindly retry" principle
# from Phase 4, applied here as a deterministic outcome rule rather than a
# random one.
RETRY_SUCCESS_IMPOSSIBLE_AFTER = 5


@dataclass
class SimulationResult:
    simulation_id: str
    transaction_id: str
    action: str
    status: str  # SUCCESS | FAILED | SKIPPED | BLOCKED
    success: bool
    simulated_recovery_amount: float
    simulated_cost: float
    message: str
    details: dict = field(default_factory=dict)
    timestamp: str = field(default_factory=utc_now_iso)


def _make_simulation_id(transaction_id: str, action: str, cost: float) -> str:
    """
    Deterministic, idempotent simulation identity: the same transaction +
    final action + cost always produces the same ID, so accidentally calling
    simulate() twice for the same approved action is detectable/idempotent
    rather than silently producing two different "events."
    """
    canonical = f"{transaction_id}|{action}|{round(cost, 2)}"
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
    return f"SIM-{digest}"


def _simulated_cost(final_action: str, transaction: Transaction, decision: Optional[DecisionResult]) -> float:
    if final_action == OFFER_LIMITED_INCENTIVE:
        # Regardless of what Decision originally proposed, Policy either
        # allowed an incentive at/under the cap or MODIFIED it down to the
        # cap — so the simulated cost is always the policy-capped value.
        # This avoids a contradictory economic figure between phases.
        return round(transaction.amount * MAX_INCENTIVE_PERCENT, 2)
    if decision is not None and decision.recommended_action == final_action:
        return max(0.0, decision.intervention_cost)
    return max(0.0, FIXED_INTERVENTION_COSTS.get(final_action, 0.0))


def _deterministic_payment_outcome(
    transaction: Transaction, customer: Optional[Customer], decision: Optional[DecisionResult]
) -> bool:
    """
    Deterministically decide whether a simulated payment attempt (RETRY_PAYMENT
    or WAIT_AND_RETRY) succeeds. No randomness — same input always gives the
    same answer.

    Preferred signal: the recovery_probability already computed by the
    Decision Engine (>= 0.5 -> simulate success). If no DecisionResult is
    available, fall back to a simple deterministic rule based on retry count
    and customer history.
    """
    if transaction.retry_count >= RETRY_SUCCESS_IMPOSSIBLE_AFTER:
        return False

    if decision is not None:
        return decision.recovery_probability >= 0.5

    if customer is not None:
        total = customer.previous_successes + customer.previous_failures
        if total >= 3:
            return (customer.previous_failures / total) < 0.5

    # No usable signal at all: default to a single optimistic attempt,
    # documented here rather than left implicit.
    return transaction.retry_count == 0


def _blocked_result(transaction: Transaction, final_action: str, message: str) -> SimulationResult:
    return SimulationResult(
        simulation_id=_make_simulation_id(transaction.transaction_id, final_action, 0.0),
        transaction_id=transaction.transaction_id,
        action=final_action,
        status=BLOCKED,
        success=False,
        simulated_recovery_amount=0.0,
        simulated_cost=0.0,
        message=message,
        details={},
    )


def simulate(
    policy_decision: PolicyDecision,
    transaction: Transaction,
    customer: Optional[Customer] = None,
    decision: Optional[DecisionResult] = None,
) -> SimulationResult:
    """
    Simulate execution of `policy_decision.final_action` — never
    `decision.recommended_action`. `decision` is accepted only as optional
    context (for recovery-probability-based retry simulation and cost
    consistency), never as the authoritative action source.
    """
    final_action = policy_decision.final_action

    if final_action not in ALL_ACTIONS:
        return _blocked_result(
            transaction, final_action,
            f"'{final_action}' is not a supported simulated action; nothing was simulated.",
        )

    # Defense-in-depth: a recovery-attempt action must be policy-allowed
    # before we simulate it at all, no matter what final_action says.
    if final_action in RECOVERY_ATTEMPT_ACTIONS and not policy_decision.allowed:
        reasons = "; ".join(policy_decision.policy_reasons) or "policy did not allow this action"
        return _blocked_result(
            transaction, final_action,
            f"Policy did not allow '{final_action}' to execute ({reasons}); simulation skipped.",
        )

    cost = _simulated_cost(final_action, transaction, decision)

    if final_action in PAYMENT_ATTEMPT_ACTIONS:
        succeeded = _deterministic_payment_outcome(transaction, customer, decision)
        if succeeded:
            recovered = round(transaction.amount, 2)
            verb = "retried" if final_action == RETRY_PAYMENT else "scheduled and retried"
            return SimulationResult(
                simulation_id=_make_simulation_id(transaction.transaction_id, final_action, cost),
                transaction_id=transaction.transaction_id,
                action=final_action,
                status=SUCCESS,
                success=True,
                simulated_recovery_amount=recovered,
                simulated_cost=cost,
                message=(
                    f"SIMULATED: payment {verb} and simulation indicates it would succeed — "
                    f"simulated recovery of ₹{recovered:,.2f}. No real charge occurred."
                ),
                details={"deterministic_basis": "recovery_probability" if decision else "history/retry_count"},
            )
        return SimulationResult(
            simulation_id=_make_simulation_id(transaction.transaction_id, final_action, cost),
            transaction_id=transaction.transaction_id,
            action=final_action,
            status=FAILED,
            success=False,
            simulated_recovery_amount=0.0,
            simulated_cost=cost,
            message=(
                f"SIMULATED: payment {'retry' if final_action == RETRY_PAYMENT else 'wait-and-retry'} "
                f"attempted and simulation indicates it would fail — no simulated recovery. "
                f"No real charge was attempted."
            ),
            details={"deterministic_basis": "recovery_probability" if decision else "history/retry_count"},
        )

    if final_action == SEND_PAYMENT_LINK:
        fake_link = f"simulation://payment-link/{transaction.transaction_id}"
        return SimulationResult(
            simulation_id=_make_simulation_id(transaction.transaction_id, final_action, cost),
            transaction_id=transaction.transaction_id,
            action=final_action,
            status=SUCCESS,
            success=True,
            simulated_recovery_amount=0.0,
            simulated_cost=cost,
            message=(
                f"SIMULATED: a payment link would be generated and sent to the customer "
                f"({fake_link}). No real link was created or sent; actual recovery depends "
                f"on a future customer action not modeled in this simulation."
            ),
            details={"simulated_link": fake_link},
        )

    if final_action == SEND_REMINDER:
        return SimulationResult(
            simulation_id=_make_simulation_id(transaction.transaction_id, final_action, cost),
            transaction_id=transaction.transaction_id,
            action=final_action,
            status=SUCCESS,
            success=True,
            simulated_recovery_amount=0.0,
            simulated_cost=cost,
            message=(
                "SIMULATED: a reminder message was generated for this transaction. "
                "It was NOT actually sent to any customer."
            ),
            details={},
        )

    if final_action == OFFER_LIMITED_INCENTIVE:
        return SimulationResult(
            simulation_id=_make_simulation_id(transaction.transaction_id, final_action, cost),
            transaction_id=transaction.transaction_id,
            action=final_action,
            status=SUCCESS,
            success=True,
            simulated_recovery_amount=0.0,
            simulated_cost=cost,
            message=(
                f"SIMULATED: a limited incentive worth ₹{cost:,.2f} "
                f"({MAX_INCENTIVE_PERCENT:.0%} policy cap applied) was generated for this "
                f"transaction. No real discount, cashback, or balance change occurred."
            ),
            details={"simulated_incentive_value": cost},
        )

    if final_action == ESCALATE_TO_HUMAN:
        task_id = _make_simulation_id(transaction.transaction_id, "ESCALATION", cost)
        return SimulationResult(
            simulation_id=_make_simulation_id(transaction.transaction_id, final_action, cost),
            transaction_id=transaction.transaction_id,
            action=final_action,
            status=SUCCESS,
            success=True,
            simulated_recovery_amount=0.0,
            simulated_cost=cost,
            message=(
                f"SIMULATED: a human-review task ({task_id}) was created for this transaction. "
                f"No real ticket was filed in any external system; no automated recovery "
                f"action was taken."
            ),
            details={"simulated_task_id": task_id},
        )

    if final_action == DO_NOT_CONTACT:
        # The reason DO_NOT_CONTACT was reached can vary (opt-out, an
        # anti-spam/contact-frequency limit, etc.) — reflect the Policy
        # Engine's actual stated reason rather than assuming a specific one.
        policy_reason = "; ".join(policy_decision.policy_reasons) or "policy directed no contact"
        return SimulationResult(
            simulation_id=_make_simulation_id(transaction.transaction_id, final_action, cost),
            transaction_id=transaction.transaction_id,
            action=final_action,
            status=SKIPPED,
            success=False,
            simulated_recovery_amount=0.0,
            simulated_cost=0.0,
            message=f"No contact was made or simulated, per policy: {policy_reason}",
            details={},
        )

    if final_action == NO_ACTION:
        return SimulationResult(
            simulation_id=_make_simulation_id(transaction.transaction_id, final_action, cost),
            transaction_id=transaction.transaction_id,
            action=final_action,
            status=SKIPPED,
            success=False,
            simulated_recovery_amount=0.0,
            simulated_cost=0.0,
            message="No recovery action was needed or simulated; transaction is already resolved.",
            details={},
        )

    # Should be unreachable: every member of ALL_ACTIONS is handled above.
    return _blocked_result(
        transaction, final_action, f"'{final_action}' has no simulation handler; nothing was simulated."
    )
