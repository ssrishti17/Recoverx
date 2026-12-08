"""
Phase 15 tests — full `run_agent_recovery_pipeline()` orchestrator, plus
the four demo scenarios from the buildathon spec (Part 9). Pure Python, no
framework dependency. Run with:

    python3 -m unittest tests.test_phase15_pipeline -v
"""
import unittest

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.api.agent_pipeline import run_agent_recovery_pipeline, AgentPipelineResult
from recoverx.api.pipeline import run_recovery_pipeline


class TestPhase15PipelineOrchestrator(unittest.TestCase):
    def test_returns_agent_pipeline_result_with_every_stage(self) -> None:
        customer = Customer(customer_id="C1", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-1", customer_id="C1", amount=4999, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        result = run_agent_recovery_pipeline(txn, customer)
        self.assertIsInstance(result, AgentPipelineResult)
        for attr in ("risk", "diagnosis", "agent", "decision", "policy", "guardrails", "simulation", "explanation", "audit_timeline"):
            self.assertTrue(hasattr(result, attr))

    def test_never_bypasses_deterministic_policy_engine(self) -> None:
        """The Simulator must only ever run the guardrail/policy-approved
        final_action, never the AI Agent's raw recommendation, whenever the
        two differ."""
        customer = Customer(customer_id="C2", opted_out=True)
        txn = Transaction(
            transaction_id="TXN-2", customer_id="C2", amount=1200, payment_method="upi",
            status="failed", failure_reason="temporary_bank_failure",
        )
        result = run_agent_recovery_pipeline(txn, customer)
        self.assertEqual(result.simulation.action, result.guardrails.final_action)

    def test_missing_customer_handled_safely(self) -> None:
        txn = Transaction(
            transaction_id="TXN-3", customer_id="C-UNKNOWN", amount=500, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        result = run_agent_recovery_pipeline(txn, customer=None)
        self.assertIsInstance(result, AgentPipelineResult)

    def test_old_pipeline_is_untouched_and_still_importable(self) -> None:
        """Backward-compatibility guard: the Phase 7 orchestrator must remain
        fully independent of anything Phase 15 added."""
        customer = Customer(customer_id="C4", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-4", customer_id="C4", amount=4999, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        old_result = run_recovery_pipeline(txn, customer)
        self.assertEqual(old_result.transaction_id, txn.transaction_id)
        self.assertFalse(hasattr(old_result, "agent"))
        self.assertFalse(hasattr(old_result, "guardrails"))

    def test_deterministic_same_transaction_twice(self) -> None:
        customer = Customer(customer_id="C5", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-5", customer_id="C5", amount=4999, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        result_a = run_agent_recovery_pipeline(txn, customer)
        result_b = run_agent_recovery_pipeline(txn, customer)
        self.assertEqual(result_a.simulation.simulated_recovery_amount, result_b.simulation.simulated_recovery_amount)
        self.assertEqual(result_a.guardrails.final_action, result_b.guardrails.final_action)


class TestPhase15DemoScenarios(unittest.TestCase):
    """Mechanical checks for the four demo scenarios required by Part 9."""

    def test_scenario_a_successful_recovery(self) -> None:
        customer = Customer(customer_id="CUST-A", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-A", customer_id="CUST-A", amount=45000, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure", retry_count=0,
        )
        result = run_agent_recovery_pipeline(txn, customer)
        self.assertEqual(result.risk.risk_level, "HIGH")
        self.assertFalse(result.guardrails.stopped)
        self.assertEqual(result.simulation.status, "SUCCESS")
        self.assertGreater(result.simulation.simulated_recovery_amount, 0)

    def test_scenario_b_customer_opt_out(self) -> None:
        customer = Customer(customer_id="CUST-B", previous_successes=5, previous_failures=1, opted_out=True)
        txn = Transaction(
            transaction_id="TXN-B", customer_id="CUST-B", amount=2500, payment_method="upi",
            status="failed", failure_reason="expired_payment_method", retry_count=0,
        )
        result = run_agent_recovery_pipeline(txn, customer)
        self.assertTrue(result.guardrails.stopped)
        self.assertEqual(result.guardrails.stop_reason, "CUSTOMER_OPTED_OUT")
        self.assertEqual(result.guardrails.final_action, "DO_NOT_CONTACT")
        self.assertEqual(result.simulation.simulated_recovery_amount, 0.0)

    def test_scenario_c_retry_limit(self) -> None:
        customer = Customer(customer_id="CUST-C", previous_successes=2, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-C", customer_id="CUST-C", amount=1500, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure", retry_count=3,
        )
        result = run_agent_recovery_pipeline(txn, customer)
        self.assertTrue(result.guardrails.stopped)
        retry_check = next(c for c in result.guardrails.checks if c.rule == "RETRY_COUNT_WITHIN_LIMIT")
        self.assertFalse(retry_check.passed)

    def test_scenario_d_permanent_failure_gets_safe_alternative_not_aggressive_retry(self) -> None:
        customer = Customer(customer_id="CUST-D", previous_successes=3, previous_failures=0)
        txn = Transaction(
            transaction_id="TXN-D", customer_id="CUST-D", amount=800, payment_method="card",
            status="failed", failure_reason="invalid_payment_details", retry_count=0,
        )
        result = run_agent_recovery_pipeline(txn, customer)
        self.assertNotIn(result.guardrails.final_action, ("RETRY_PAYMENT", "WAIT_AND_RETRY"))
        permanent_check = next(c for c in result.guardrails.checks if c.rule == "FAILURE_NOT_PERMANENT_FOR_RETRY")
        self.assertTrue(permanent_check.passed)


if __name__ == "__main__":
    unittest.main(verbosity=2)
