"""
Guardrail models (Phase 15, Parts 3 & 4).

`MerchantRecoveryPolicy` is the small, merchant-configurable settings object
requested in Part 4: retry/probability/value thresholds, an allow-list of
actions, and two on/off switches. Safe defaults only — no complexity beyond
what the spec asks for.

`GuardrailCheck` / `GuardrailResult` are the structured, auditable output of
`recoverx.guardrails.engine.evaluate_guardrails()` — every rule the spec
asks to be "visible in the API response and audit trail" (Part 3) is one
named entry in `GuardrailResult.checks`.
"""
from dataclasses import dataclass, field
from typing import Optional

from recoverx.decision.engine import ALL_ACTIONS
from recoverx.policy.engine import MAX_AUTOMATED_RETRIES


@dataclass(frozen=True)
class MerchantRecoveryPolicy:
    """
    Merchant-configurable recovery policy. All fields have safe defaults so a
    caller (API, evaluation, tests) never has to specify anything to get
    sensible, conservative behavior identical to the existing Policy Engine's
    own defaults wherever the two overlap (e.g. `max_retries` mirrors
    `recoverx.policy.engine.MAX_AUTOMATED_RETRIES`).
    """

    # Rule 3 — maximum automated retries before the guardrail layer stops
    # recommending further blind retries. Mirrors the Policy Engine's own
    # MAX_AUTOMATED_RETRIES by default so the two layers agree unless a
    # merchant explicitly configures otherwise.
    max_retries: int = MAX_AUTOMATED_RETRIES

    # Rule 5 — below this recovery_probability, an automated recovery attempt
    # is not confident enough to run unattended.
    min_recovery_probability: float = 0.30

    # Rule 6 — below this expected net recovery (INR), the money at stake
    # does not justify an automated action (or a human's time).
    min_expected_recovery_value: float = 10.0

    # Rule 7 — the fixed catalogue of actions this merchant permits the
    # agent to take automatically. Defaults to every action the Decision
    # Engine can ever recommend (i.e. no additional restriction).
    allowed_actions: frozenset = field(default_factory=lambda: frozenset(ALL_ACTIONS))

    # Rule 2 — whether opted-out customers are protected from contact
    # actions. Defaults to True; the Policy Engine already enforces this
    # unconditionally (Phase 5), so setting this False does NOT re-enable
    # contact — it only removes the guardrail layer's *own* redundant check
    # (see engine.py), because opt-out protection is a hard safety rule, not
    # a merchant preference, and is never actually bypassable end-to-end.
    customer_opt_out_protection: bool = True

    # Rule 8/9 (automation toggle) — if False, every action that would
    # otherwise run automatically is instead routed to human escalation.
    automatic_action_enabled: bool = True


DEFAULT_MERCHANT_POLICY = MerchantRecoveryPolicy()


@dataclass
class GuardrailCheck:
    rule: str
    passed: bool
    message: str


@dataclass
class GuardrailResult:
    transaction_id: str
    checks: list[GuardrailCheck] = field(default_factory=list)
    stopped: bool = False
    stop_reason: Optional[str] = None
    final_action: str = ""
    allowed: bool = False
    # True when this layer changed the action Policy already approved (i.e.
    # it can only ever narrow permission further, never grant more of it —
    # see engine.py's module docstring).
    narrowed: bool = False

    @property
    def summary(self) -> str:
        return "BLOCKED" if self.stopped else "ALLOWED"
