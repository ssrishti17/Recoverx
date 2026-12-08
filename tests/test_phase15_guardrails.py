"""
Phase 15 tests — Explicit Agent Guardrails & Merchant Recovery Policy. Pure
Python, no framework dependency. Run with:

    python3 -m unittest tests.test_phase15_guardrails -v
"""
import unittest
from dataclasses import replace

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.risk_engine.engine import assess_risk
from recoverx.diagnosis.engine import diagnose, EXPIRED_PAYMENT_METHOD
from recoverx.decision.engine import (
    decide,
    DecisionResult,
    RETRY_PAYMENT,
    SEND_PAYMENT_LINK,
    ESCALATE_TO_HUMAN,
    DO_NOT_CONTACT,
)
from recoverx.policy.engine import evaluate_policy
from recoverx.guardrails.engine import evaluate_guardrails
from recoverx.guardrails.models import MerchantRecoveryPolicy, DEFAULT_MERCHANT_POLICY, GuardrailResult


def _pipeline_stages(transaction, customer=None):
    risk = assess_risk(transaction, customer)
    diagnosis = diagnose(transaction, customer, risk)
    decision = decide(transaction, diagnosis, customer, risk)
    policy = evaluate_policy(transaction, decision, customer, diagnosis, risk)
    return risk, diagnosis, decision, policy


class TestPhase15GuardrailsOptOut(unittest.TestCase):
    def test_opted_out_customer_blocks_contact_action(self) -> None:
        customer = Customer(customer_id="C1", previous_successes=5, previous_failures=1, opted_out=True)
        txn = Transaction(
            transaction_id="TXN-1", customer_id="C1", amount=2000, payment_method="card",
            status="failed", failure_reason="expired_payment_method",
        )
        risk, diagnosis, decision, policy = _pipeline_stages(txn, customer)
        # decide() already short-circuits an opted-out customer to
        # DO_NOT_CONTACT (Phase 4), which Policy then trivially ALLOWs (Phase
        # 5) since DO_NOT_CONTACT is always safe — the guardrail layer must
        # still report this as a STOPPED pipeline (no recovery action runs),
        # even though `allowed` is True in the "this safe action may proceed"
        # sense, exactly mirroring the Policy Engine's own convention.
        guardrail = evaluate_guardrails(txn, diagnosis, decision, policy, customer)
        self.assertTrue(guardrail.stopped)
        self.assertEqual(guardrail.stop_reason, "CUSTOMER_OPTED_OUT")
        self.assertEqual(guardrail.final_action, DO_NOT_CONTACT)

    def test_opt_out_check_reflected_in_checklist(self) -> None:
        customer = Customer(customer_id="C2", opted_out=True)
        txn = Transaction(
            transaction_id="TXN-2", customer_id="C2", amount=500, payment_method="upi",
            status="failed", failure_reason="customer_abandoned",
        )
        risk, diagnosis, decision, policy = _pipeline_stages(txn, customer)
        guardrail = evaluate_guardrails(txn, diagnosis, decision, policy, customer)
        opt_out_check = next(c for c in guardrail.checks if c.rule == "CUSTOMER_NOT_OPTED_OUT")
        self.assertFalse(opt_out_check.passed)


class TestPhase15GuardrailsRetryLimit(unittest.TestCase):
    def test_retry_count_at_limit_fails_checklist_entry(self) -> None:
        customer = Customer(customer_id="C3", previous_successes=2, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-3", customer_id="C3", amount=1000, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure", retry_count=3,
        )
        risk, diagnosis, decision, policy = _pipeline_stages(txn, customer)
        guardrail = evaluate_guardrails(txn, diagnosis, decision, policy, customer)
        retry_check = next(c for c in guardrail.checks if c.rule == "RETRY_COUNT_WITHIN_LIMIT")
        self.assertFalse(retry_check.passed)
        self.assertTrue(guardrail.stopped)

    def test_low_retry_count_passes_checklist_entry(self) -> None:
        customer = Customer(customer_id="C4", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-4", customer_id="C4", amount=1000, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure", retry_count=0,
        )
        risk, diagnosis, decision, policy = _pipeline_stages(txn, customer)
        guardrail = evaluate_guardrails(txn, diagnosis, decision, policy, customer)
        retry_check = next(c for c in guardrail.checks if c.rule == "RETRY_COUNT_WITHIN_LIMIT")
        self.assertTrue(retry_check.passed)


class TestPhase15GuardrailsAlreadySucceeded(unittest.TestCase):
    def test_successful_payment_stops_pipeline(self) -> None:
        customer = Customer(customer_id="C5")
        txn = Transaction(
            transaction_id="TXN-5", customer_id="C5", amount=999, payment_method="card", status="success",
        )
        risk, diagnosis, decision, policy = _pipeline_stages(txn, customer)
        guardrail = evaluate_guardrails(txn, diagnosis, decision, policy, customer)
        self.assertTrue(guardrail.stopped)
        self.assertEqual(guardrail.stop_reason, "PAYMENT_ALREADY_SUCCEEDED")


class TestPhase15GuardrailsPermanentFailure(unittest.TestCase):
    def test_aggressive_retry_on_permanent_failure_is_blocked(self) -> None:
        """Defense-in-depth: even if a DecisionResult somehow recommended
        RETRY_PAYMENT for a structurally non-retryable root cause, the
        guardrail layer must still stop it. The real Decision Engine rarely
        does this (its own economics already avoid it — see
        recoverx/guardrails/engine.py's module docstring) so we construct
        the scenario explicitly to prove the safety net actually works."""
        customer = Customer(customer_id="C6", previous_successes=1, previous_failures=0)
        txn = Transaction(
            transaction_id="TXN-6", customer_id="C6", amount=500, payment_method="card",
            status="failed", failure_reason="expired_payment_method",
        )
        risk = assess_risk(txn, customer)
        diagnosis = diagnose(txn, customer, risk)
        self.assertEqual(diagnosis.root_cause, EXPIRED_PAYMENT_METHOD)
        forced_decision = DecisionResult(
            transaction_id=txn.transaction_id,
            recommended_action=RETRY_PAYMENT,
            recovery_probability=0.5,
            expected_recovery=250.0,
            intervention_cost=5.0,
            expected_net_recovery=245.0,
            confidence=0.8,
            reason="test-forced retry recommendation on a permanent-failure root cause",
        )
        policy = evaluate_policy(txn, forced_decision, customer, diagnosis, risk)
        # Policy alone would allow it (it has no "permanent failure" rule).
        self.assertTrue(policy.allowed)
        guardrail = evaluate_guardrails(txn, diagnosis, forced_decision, policy, customer)
        self.assertTrue(guardrail.stopped)
        self.assertEqual(guardrail.stop_reason, "PERMANENT_FAILURE_NO_AGGRESSIVE_RETRY")
        self.assertNotEqual(guardrail.final_action, RETRY_PAYMENT)

    def test_safe_alternative_for_permanent_failure_passes(self) -> None:
        """The common, real-world case: the Decision Engine already picks a
        safe alternative (SEND_PAYMENT_LINK) for a permanent-failure root
        cause, so the guardrail should pass this check, not block."""
        customer = Customer(customer_id="C7", previous_successes=3, previous_failures=0)
        txn = Transaction(
            transaction_id="TXN-7", customer_id="C7", amount=800, payment_method="card",
            status="failed", failure_reason="invalid_payment_details",
        )
        risk, diagnosis, decision, policy = _pipeline_stages(txn, customer)
        self.assertEqual(decision.recommended_action, SEND_PAYMENT_LINK)
        guardrail = evaluate_guardrails(txn, diagnosis, decision, policy, customer)
        permanent_check = next(c for c in guardrail.checks if c.rule == "FAILURE_NOT_PERMANENT_FOR_RETRY")
        self.assertTrue(permanent_check.passed)
        self.assertFalse(guardrail.stopped)


class TestPhase15GuardrailsThresholds(unittest.TestCase):
    def test_low_recovery_probability_below_configured_threshold_stops(self) -> None:
        customer = Customer(customer_id="C8", previous_successes=1, previous_failures=0)
        txn = Transaction(
            transaction_id="TXN-8", customer_id="C8", amount=1000, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        risk, diagnosis, decision, policy = _pipeline_stages(txn, customer)
        strict_policy = MerchantRecoveryPolicy(min_recovery_probability=0.99)
        guardrail = evaluate_guardrails(txn, diagnosis, decision, policy, customer, strict_policy)
        self.assertTrue(guardrail.stopped)
        self.assertEqual(guardrail.stop_reason, "RECOVERY_PROBABILITY_BELOW_THRESHOLD")

    def test_low_expected_value_below_configured_minimum_stops(self) -> None:
        customer = Customer(customer_id="C9", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-9", customer_id="C9", amount=1000, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        risk, diagnosis, decision, policy = _pipeline_stages(txn, customer)
        strict_policy = MerchantRecoveryPolicy(min_expected_recovery_value=1_000_000.0)
        guardrail = evaluate_guardrails(txn, diagnosis, decision, policy, customer, strict_policy)
        self.assertTrue(guardrail.stopped)
        self.assertEqual(guardrail.stop_reason, "EXPECTED_VALUE_BELOW_MINIMUM")

    def test_thresholds_do_not_apply_to_always_safe_actions(self) -> None:
        """A very strict threshold must not turn an already-safe outcome
        (already succeeded, no-op) into a spurious stop-reason change."""
        customer = Customer(customer_id="C10")
        txn = Transaction(
            transaction_id="TXN-10", customer_id="C10", amount=500, payment_method="card", status="success",
        )
        risk, diagnosis, decision, policy = _pipeline_stages(txn, customer)
        strict_policy = MerchantRecoveryPolicy(min_recovery_probability=0.99, min_expected_recovery_value=1e9)
        guardrail = evaluate_guardrails(txn, diagnosis, decision, policy, customer, strict_policy)
        self.assertEqual(guardrail.stop_reason, "PAYMENT_ALREADY_SUCCEEDED")


class TestPhase15GuardrailsInvalidAction(unittest.TestCase):
    def test_invalid_action_is_blocked(self) -> None:
        customer = Customer(customer_id="C11")
        txn = Transaction(
            transaction_id="TXN-11", customer_id="C11", amount=500, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        risk = assess_risk(txn, customer)
        diagnosis = diagnose(txn, customer, risk)
        bogus_decision = DecisionResult(
            transaction_id=txn.transaction_id,
            recommended_action="TOTALLY_MADE_UP_ACTION",
            recovery_probability=0.9,
            expected_recovery=450.0,
            intervention_cost=0.0,
            expected_net_recovery=450.0,
            confidence=0.9,
            reason="test-forced invalid action",
        )
        policy = evaluate_policy(txn, bogus_decision, customer, diagnosis, risk)
        self.assertFalse(policy.allowed)
        self.assertIn("INVALID_ACTION", policy.blocked_rules)
        guardrail = evaluate_guardrails(txn, diagnosis, bogus_decision, policy, customer)
        self.assertTrue(guardrail.stopped)
        info_check = next(c for c in guardrail.checks if c.rule == "REQUIRED_INFORMATION_VALID")
        self.assertFalse(info_check.passed)


class TestPhase15GuardrailsMerchantPolicyConfig(unittest.TestCase):
    def test_disallowed_action_is_blocked(self) -> None:
        customer = Customer(customer_id="C12", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-12", customer_id="C12", amount=1000, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        risk, diagnosis, decision, policy = _pipeline_stages(txn, customer)
        restrictive_policy = MerchantRecoveryPolicy(allowed_actions=frozenset({DO_NOT_CONTACT}))
        guardrail = evaluate_guardrails(txn, diagnosis, decision, policy, customer, restrictive_policy)
        self.assertTrue(guardrail.stopped)
        self.assertEqual(guardrail.stop_reason, "ACTION_NOT_PERMITTED_BY_MERCHANT_POLICY")

    def test_automatic_action_disabled_routes_to_escalation(self) -> None:
        customer = Customer(customer_id="C13", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-13", customer_id="C13", amount=1000, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        risk, diagnosis, decision, policy = _pipeline_stages(txn, customer)
        no_auto_policy = MerchantRecoveryPolicy(automatic_action_enabled=False)
        guardrail = evaluate_guardrails(txn, diagnosis, decision, policy, customer, no_auto_policy)
        self.assertEqual(guardrail.final_action, ESCALATE_TO_HUMAN)
        self.assertEqual(guardrail.stop_reason, "AUTOMATIC_ACTION_DISABLED")

    def test_default_merchant_policy_has_safe_defaults(self) -> None:
        self.assertGreater(DEFAULT_MERCHANT_POLICY.max_retries, 0)
        self.assertGreaterEqual(DEFAULT_MERCHANT_POLICY.min_recovery_probability, 0.0)
        self.assertLessEqual(DEFAULT_MERCHANT_POLICY.min_recovery_probability, 1.0)
        self.assertTrue(DEFAULT_MERCHANT_POLICY.customer_opt_out_protection)
        self.assertTrue(DEFAULT_MERCHANT_POLICY.automatic_action_enabled)


class TestPhase15GuardrailsPolicyOverridesAgent(unittest.TestCase):
    def test_guardrails_never_widen_a_policy_block(self) -> None:
        """Mechanical proof that guardrails can only narrow, never loosen,
        what the Policy Engine already decided. Uses the high-value
        escalation rule (Policy Rule 3) to reach a genuine `allowed=False`
        without the Decision Engine's own opt-out short-circuit masking it."""
        customer = Customer(customer_id="C14", previous_successes=8, previous_failures=1, opted_out=False)
        txn = Transaction(
            transaction_id="TXN-14", customer_id="C14", amount=200_000, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        risk, diagnosis, decision, policy = _pipeline_stages(txn, customer)
        self.assertFalse(policy.allowed)
        # Even with the most permissive possible merchant policy...
        permissive_policy = MerchantRecoveryPolicy(
            min_recovery_probability=0.0, min_expected_recovery_value=0.0, automatic_action_enabled=True,
        )
        guardrail = evaluate_guardrails(txn, diagnosis, decision, policy, customer, permissive_policy)
        # ...the guardrail layer must still respect Policy's block.
        self.assertFalse(guardrail.allowed)
        self.assertEqual(guardrail.final_action, policy.final_action)

    def test_guardrails_can_narrow_a_policy_allow(self) -> None:
        customer = Customer(customer_id="C15", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-15", customer_id="C15", amount=1000, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        risk, diagnosis, decision, policy = _pipeline_stages(txn, customer)
        self.assertTrue(policy.allowed)
        strict_policy = MerchantRecoveryPolicy(min_recovery_probability=0.999)
        guardrail = evaluate_guardrails(txn, diagnosis, decision, policy, customer, strict_policy)
        self.assertTrue(guardrail.narrowed)
        self.assertFalse(guardrail.allowed)

    def test_guardrail_result_is_returned_for_every_case(self) -> None:
        from recoverx.dataset.generator import generate_synthetic_dataset

        cases = generate_synthetic_dataset(n=100, seed=42)
        for case in cases:
            risk, diagnosis, decision, policy = _pipeline_stages(case.transaction, case.customer)
            guardrail = evaluate_guardrails(case.transaction, diagnosis, decision, policy, case.customer)
            self.assertIsInstance(guardrail, GuardrailResult)
            self.assertGreater(len(guardrail.checks), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
