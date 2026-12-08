"""
Phase 8 tests. Pure Python, no framework dependency. Run with:

    python3 -m unittest tests.test_phase8 -v
"""
import ast
import inspect
import unittest
from datetime import datetime, timedelta, timezone

from recoverx.models import Customer
from recoverx.checkout.models import CheckoutSession
from recoverx.checkout.detection import (
    detect_abandonment,
    ABANDONMENT_THRESHOLD_MINUTES,
    PAYMENT_NOT_ATTEMPTED,
    UNKNOWN,
)
from recoverx.checkout import detection as detection_module
from recoverx.api.pipeline import run_checkout_abandonment_pipeline
from recoverx.decision.engine import SEND_PAYMENT_LINK, SEND_REMINDER, OFFER_LIMITED_INCENTIVE, ESCALATE_TO_HUMAN, DO_NOT_CONTACT, NO_ACTION, RETRY_PAYMENT
from recoverx.policy.engine import MAX_CONTACT_ATTEMPTS


NOW = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)


def make_checkout(
    checkout_id="CHK-1",
    customer_id="CUST-X",
    amount=1000,
    started_minutes_ago=None,
    last_activity_minutes_ago=45,
    payment_attempted=False,
    payment_status=None,
    previous_recovery_attempts=0,
):
    # A checkout must start at or before its last activity. If the caller
    # didn't explicitly set started_minutes_ago, derive a safe value that's
    # always >= last_activity_minutes_ago (started further in the past).
    if started_minutes_ago is None:
        started_minutes_ago = last_activity_minutes_ago + 15
    return CheckoutSession(
        checkout_id=checkout_id,
        customer_id=customer_id,
        amount=amount,
        checkout_started_at=NOW - timedelta(minutes=started_minutes_ago),
        last_activity_at=NOW - timedelta(minutes=last_activity_minutes_ago),
        payment_attempted=payment_attempted,
        payment_status=payment_status,
        previous_recovery_attempts=previous_recovery_attempts,
    )


class TestPhase8Detection(unittest.TestCase):
    def test_01_active_checkout_not_abandoned(self) -> None:
        checkout = make_checkout(last_activity_minutes_ago=5)  # well within threshold
        result = detect_abandonment(checkout, NOW)
        self.assertFalse(result.is_abandoned)

    def test_02_recently_completed_checkout_not_abandonment_opportunity(self) -> None:
        checkout = make_checkout(payment_attempted=True, payment_status="success", last_activity_minutes_ago=2)
        result = detect_abandonment(checkout, NOW)
        self.assertFalse(result.is_abandoned)
        self.assertEqual(result.amount_at_risk, 0.0)

    def test_03_checkout_older_than_threshold_no_completion_is_abandoned(self) -> None:
        checkout = make_checkout(last_activity_minutes_ago=ABANDONMENT_THRESHOLD_MINUTES + 5)
        result = detect_abandonment(checkout, NOW)
        self.assertTrue(result.is_abandoned)

    def test_04_abandoned_checkout_identifies_correctly(self) -> None:
        checkout = make_checkout(last_activity_minutes_ago=60)
        result = detect_abandonment(checkout, NOW)
        self.assertTrue(result.is_abandoned)
        self.assertEqual(result.abandonment_reason, PAYMENT_NOT_ATTEMPTED)

    def test_05_revenue_at_risk_equals_checkout_amount(self) -> None:
        checkout = make_checkout(amount=7500, last_activity_minutes_ago=60)
        result = detect_abandonment(checkout, NOW)
        self.assertEqual(result.amount_at_risk, 7500.0)

    def test_06_payment_failure_not_classified_as_pure_abandonment(self) -> None:
        checkout = make_checkout(payment_attempted=True, payment_status="failed", last_activity_minutes_ago=60)
        result = detect_abandonment(checkout, NOW)
        self.assertFalse(result.is_abandoned)

    def test_07_unknown_cause_not_fabricated(self) -> None:
        checkout = make_checkout(last_activity_minutes_ago=60)
        result = detect_abandonment(checkout, NOW)
        # only PAYMENT_NOT_ATTEMPTED (provable) or UNKNOWN are ever returned —
        # never a specific unproven cause like PAYMENT_PAGE_ABANDONMENT
        self.assertIn(result.abandonment_reason, {PAYMENT_NOT_ATTEMPTED, UNKNOWN})
        self.assertIn("unknown", result.explanation.lower())

    def test_16_invalid_checkout_data_rejected_safely(self) -> None:
        with self.assertRaises(ValueError):
            CheckoutSession(
                checkout_id="CHK-BAD",
                customer_id="CUST-BAD",
                amount=1000,
                checkout_started_at=NOW,
                last_activity_at=NOW - timedelta(minutes=10),  # before start -- invalid
            )
        with self.assertRaises(ValueError):
            CheckoutSession(
                checkout_id="CHK-BAD2",
                customer_id="CUST-BAD2",
                amount=1000,
                checkout_started_at=NOW,
                last_activity_at=NOW,
                payment_attempted=True,
                payment_status=None,  # inconsistent: attempted but no status
            )

    def test_17_completed_checkout_zero_recovery_opportunity(self) -> None:
        checkout = make_checkout(payment_attempted=True, payment_status="success")
        result = detect_abandonment(checkout, NOW)
        self.assertFalse(result.is_abandoned)
        self.assertEqual(result.amount_at_risk, 0.0)

    def test_18_missing_optional_information_degrades_safely(self) -> None:
        # no transaction_id, no previous_recovery_attempts override -- all optional
        checkout = CheckoutSession(
            checkout_id="CHK-MIN",
            customer_id="CUST-MIN",
            amount=500,
            checkout_started_at=NOW - timedelta(minutes=60),
            last_activity_at=NOW - timedelta(minutes=45),
        )
        result = detect_abandonment(checkout, NOW)
        self.assertTrue(result.is_abandoned)

    def test_detection_is_deterministic(self) -> None:
        checkout = make_checkout(last_activity_minutes_ago=60)
        result_a = detect_abandonment(checkout, NOW)
        result_b = detect_abandonment(checkout, NOW)
        self.assertEqual(result_a.is_abandoned, result_b.is_abandoned)
        self.assertEqual(result_a.abandonment_age_minutes, result_b.abandonment_age_minutes)
        self.assertEqual(result_a.amount_at_risk, result_b.amount_at_risk)

    def test_detection_does_not_access_external_apis_or_database(self) -> None:
        tree = ast.parse(inspect.getsource(detection_module))
        imported_modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_modules.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module)
        self.assertNotIn("sqlite3", imported_modules)
        self.assertFalse(any(m.startswith("recoverx.database") for m in imported_modules))
        forbidden = ["requests.", "urllib.request", "socket."]
        source = inspect.getsource(detection_module)
        for token in forbidden:
            self.assertNotIn(token, source)


class TestPhase8FullWorkflow(unittest.TestCase):
    def test_08_strong_history_customer_sensible_recommendation(self) -> None:
        customer = Customer(customer_id="CUST-8", previous_successes=8, previous_failures=1)
        checkout = make_checkout(customer_id="CUST-8", amount=2000, last_activity_minutes_ago=60)
        result = run_checkout_abandonment_pipeline(checkout, customer, reference_time=NOW)
        self.assertIsNotNone(result.pipeline)
        self.assertIn(
            result.pipeline.simulation.action,
            {SEND_REMINDER, SEND_PAYMENT_LINK, OFFER_LIMITED_INCENTIVE},
        )

    def test_09_opted_out_customer_no_contact_action(self) -> None:
        customer = Customer(customer_id="CUST-9", opted_out=True)
        checkout = make_checkout(customer_id="CUST-9", amount=2000, last_activity_minutes_ago=60)
        result = run_checkout_abandonment_pipeline(checkout, customer, reference_time=NOW)
        self.assertEqual(result.pipeline.simulation.action, DO_NOT_CONTACT)

    def test_10_high_value_checkout_respects_safety_policy(self) -> None:
        customer = Customer(customer_id="CUST-10", previous_successes=5, previous_failures=1)
        checkout = make_checkout(customer_id="CUST-10", amount=80000, last_activity_minutes_ago=60)
        result = run_checkout_abandonment_pipeline(checkout, customer, reference_time=NOW)
        self.assertEqual(result.pipeline.policy.decision, "ESCALATE")
        self.assertEqual(result.pipeline.simulation.action, ESCALATE_TO_HUMAN)

    def test_11_repeated_recovery_attempts_safely_limited(self) -> None:
        customer = Customer(customer_id="CUST-11", previous_successes=4, previous_failures=1)
        checkout = make_checkout(
            customer_id="CUST-11", amount=2000, last_activity_minutes_ago=60,
            previous_recovery_attempts=MAX_CONTACT_ATTEMPTS,
        )
        result = run_checkout_abandonment_pipeline(checkout, customer, reference_time=NOW)
        self.assertNotIn(result.pipeline.simulation.action, {SEND_REMINDER, SEND_PAYMENT_LINK, OFFER_LIMITED_INCENTIVE})
        self.assertIn("MAX_CONTACT_ATTEMPTS", result.pipeline.policy.blocked_rules)

    def test_12_policy_overrides_unsafe_decision(self) -> None:
        # high value forces policy override regardless of how attractive the
        # decision's expected net recovery looked
        customer = Customer(customer_id="CUST-12", previous_successes=10, previous_failures=0)
        checkout = make_checkout(customer_id="CUST-12", amount=90000, last_activity_minutes_ago=60)
        result = run_checkout_abandonment_pipeline(checkout, customer, reference_time=NOW)
        self.assertFalse(result.pipeline.policy.allowed)

    def test_13_simulator_executes_only_policy_approved_action(self) -> None:
        customer = Customer(customer_id="CUST-13", previous_successes=4, previous_failures=1)
        checkout = make_checkout(customer_id="CUST-13", amount=2000, last_activity_minutes_ago=60)
        result = run_checkout_abandonment_pipeline(checkout, customer, reference_time=NOW)
        self.assertEqual(result.pipeline.simulation.action, result.pipeline.policy.final_action)

    def test_14_no_real_network_side_effects(self) -> None:
        # inherited guarantee from Phase 6 -- confirm it still holds when
        # reached via the checkout-abandonment path
        customer = Customer(customer_id="CUST-14", previous_successes=4, previous_failures=1)
        checkout = make_checkout(customer_id="CUST-14", amount=1500, last_activity_minutes_ago=60)
        result = run_checkout_abandonment_pipeline(checkout, customer, reference_time=NOW)
        self.assertIn("SIMULATED", result.pipeline.simulation.message)

    def test_15_deterministic_output(self) -> None:
        customer = Customer(customer_id="CUST-15", previous_successes=4, previous_failures=1)
        checkout = make_checkout(customer_id="CUST-15", amount=1500, last_activity_minutes_ago=60)
        result_a = run_checkout_abandonment_pipeline(checkout, customer, reference_time=NOW)
        result_b = run_checkout_abandonment_pipeline(checkout, customer, reference_time=NOW)
        self.assertEqual(result_a.pipeline.decision.recommended_action, result_b.pipeline.decision.recommended_action)
        self.assertEqual(result_a.pipeline.simulation.simulation_id, result_b.pipeline.simulation.simulation_id)

    def test_19_existing_failed_payment_behavior_unchanged(self) -> None:
        # run the ORIGINAL Workflow A pipeline directly and confirm it still
        # behaves exactly as it did in Phase 7 -- proves Phase 8 didn't alter it
        from recoverx.api.pipeline import run_recovery_pipeline
        from recoverx.models import Transaction
        customer = Customer(customer_id="CUST-19", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-19", customer_id="CUST-19", amount=4999,
            payment_method="card", status="failed",
            failure_reason="temporary_bank_failure", retry_count=0,
        )
        result = run_recovery_pipeline(txn, customer)
        self.assertEqual(result.decision.recommended_action, RETRY_PAYMENT)
        self.assertEqual(result.policy.decision, "ALLOW")

    def test_20_full_checkout_abandonment_workflow_end_to_end(self) -> None:
        customer = Customer(customer_id="CUST-20", previous_successes=6, previous_failures=1)
        checkout = make_checkout(customer_id="CUST-20", amount=3499, last_activity_minutes_ago=45)
        result = run_checkout_abandonment_pipeline(checkout, customer, reference_time=NOW)
        self.assertTrue(result.abandonment.is_abandoned)
        self.assertIsNotNone(result.pipeline)
        self.assertEqual(result.pipeline.diagnosis.root_cause, "CHECKOUT_ABANDONMENT")
        self.assertIsNotNone(result.pipeline.decision)
        self.assertIsNotNone(result.pipeline.policy)
        self.assertIsNotNone(result.pipeline.simulation)

    def test_completed_checkout_skips_all_engines(self) -> None:
        checkout = make_checkout(payment_attempted=True, payment_status="success")
        result = run_checkout_abandonment_pipeline(checkout, reference_time=NOW)
        self.assertIsNone(result.pipeline)

    def test_missing_customer_handled_safely(self) -> None:
        checkout = make_checkout(last_activity_minutes_ago=60)
        result = run_checkout_abandonment_pipeline(checkout, customer=None, reference_time=NOW)
        self.assertIsNotNone(result.pipeline)


if __name__ == "__main__":
    unittest.main(verbosity=2)
