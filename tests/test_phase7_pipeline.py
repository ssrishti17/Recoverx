"""
Phase 7 pipeline orchestrator tests (pure Python — no FastAPI/Pydantic needed).
Run with:

    python3 -m unittest tests.test_phase7_pipeline -v
"""
import ast
import inspect
import unittest

from recoverx.models import Customer, Transaction
from recoverx.api.pipeline import run_recovery_pipeline, PipelineResult
from recoverx.api import pipeline as pipeline_module
from recoverx.decision.engine import RETRY_PAYMENT, ESCALATE_TO_HUMAN, DO_NOT_CONTACT, NO_ACTION
from recoverx.simulator.simulator import SUCCESS, SKIPPED


def make_txn(txn_id, failure_reason=None, status="failed", retry_count=0, amount=3000, customer_id="CUST-X", payment_method="card"):
    return Transaction(
        transaction_id=txn_id, customer_id=customer_id, amount=amount,
        payment_method=payment_method, status=status,
        failure_reason=failure_reason, retry_count=retry_count,
    )


class TestPhase7PipelineOrchestrator(unittest.TestCase):
    def test_full_pipeline_runs_all_five_stages(self) -> None:
        customer = Customer(customer_id="CUST-1", previous_successes=8, previous_failures=1)
        txn = make_txn("TXN-P7-1", "temporary_bank_failure", customer_id="CUST-1")
        result = run_recovery_pipeline(txn, customer)
        self.assertIsInstance(result, PipelineResult)
        self.assertEqual(result.transaction_id, "TXN-P7-1")
        self.assertIsNotNone(result.risk)
        self.assertIsNotNone(result.diagnosis)
        self.assertIsNotNone(result.decision)
        self.assertIsNotNone(result.policy)
        self.assertIsNotNone(result.simulation)

    def test_opted_out_customer_respected_through_pipeline(self) -> None:
        customer = Customer(customer_id="CUST-2", opted_out=True)
        txn = make_txn("TXN-P7-2", "expired_payment_method", customer_id="CUST-2")
        result = run_recovery_pipeline(txn, customer)
        self.assertEqual(result.policy.final_action, DO_NOT_CONTACT)
        self.assertEqual(result.simulation.action, DO_NOT_CONTACT)
        self.assertEqual(result.simulation.status, SKIPPED)

    def test_high_value_transaction_escalates_through_pipeline(self) -> None:
        customer = Customer(customer_id="CUST-3", previous_successes=8, previous_failures=1)
        txn = make_txn("TXN-P7-3", "temporary_bank_failure", amount=80000, customer_id="CUST-3")
        result = run_recovery_pipeline(txn, customer)
        self.assertEqual(result.policy.decision, "ESCALATE")
        self.assertEqual(result.simulation.action, ESCALATE_TO_HUMAN)

    def test_retry_limit_respected_through_pipeline(self) -> None:
        customer = Customer(customer_id="CUST-4", previous_successes=1, previous_failures=5)
        txn = make_txn("TXN-P7-4", "temporary_bank_failure", retry_count=5, customer_id="CUST-4")
        result = run_recovery_pipeline(txn, customer)
        self.assertNotEqual(result.simulation.action, RETRY_PAYMENT)

    def test_already_successful_transaction_terminal_through_pipeline(self) -> None:
        customer = Customer(customer_id="CUST-5")
        txn = Transaction(transaction_id="TXN-P7-5", customer_id="CUST-5", amount=1000, payment_method="card", status="success")
        result = run_recovery_pipeline(txn, customer)
        self.assertEqual(result.policy.final_action, NO_ACTION)
        self.assertEqual(result.simulation.status, SKIPPED)

    def test_unknown_failure_reason_through_pipeline(self) -> None:
        customer = Customer(customer_id="CUST-6")
        txn = make_txn("TXN-P7-6", "a_reason_never_seen_before", customer_id="CUST-6")
        result = run_recovery_pipeline(txn, customer)
        self.assertEqual(result.diagnosis.root_cause, "UNKNOWN")

    def test_simulator_receives_policy_decision_not_decision_result(self) -> None:
        # mechanical proof: read the orchestrator's source and confirm the call
        # to simulate() passes `policy`, never `decision`, as the action-authority arg
        source = inspect.getsource(pipeline_module.run_recovery_pipeline)
        tree = ast.parse(source)
        simulate_calls = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "simulate"
        ]
        self.assertEqual(len(simulate_calls), 1, "run_recovery_pipeline must call simulate() exactly once")
        first_arg = simulate_calls[0].args[0]
        self.assertEqual(getattr(first_arg, "id", None), "policy")

    def test_deterministic_same_request_twice(self) -> None:
        customer = Customer(customer_id="CUST-7", previous_successes=4, previous_failures=2)
        txn = make_txn("TXN-P7-7", "insufficient_funds", customer_id="CUST-7")
        result_a = run_recovery_pipeline(txn, customer)
        result_b = run_recovery_pipeline(txn, customer)
        self.assertEqual(result_a.decision.recommended_action, result_b.decision.recommended_action)
        self.assertEqual(result_a.policy.final_action, result_b.policy.final_action)
        self.assertEqual(result_a.simulation.simulation_id, result_b.simulation.simulation_id)

    def test_orchestrator_has_no_business_logic_of_its_own(self) -> None:
        # mechanical proof: the orchestrator module defines no scoring/threshold
        # CONSTANTS of its own -- everything numeric comes from the engines.
        # Checked via AST (actual module-level assignments only) rather than a
        # raw text search, since a raw search would false-positive on comments
        # that merely *reference* a constant defined in another module (e.g.
        # a comment explaining that a value is "reused by Policy's
        # MAX_CONTACT_ATTEMPTS rule" is not a business-logic constant here).
        tree = ast.parse(inspect.getsource(pipeline_module))
        suspicious_names = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and any(
                getattr(t, "id", "").isupper() and ("MAX_" in getattr(t, "id", "") or "THRESHOLD" in getattr(t, "id", ""))
                for t in node.targets
            ):
                suspicious_names.extend(getattr(t, "id", "") for t in node.targets)
        self.assertEqual(
            suspicious_names, [],
            f"orchestrator should not define its own threshold constants, found: {suspicious_names}",
        )

    def test_missing_customer_handled_safely(self) -> None:
        txn = make_txn("TXN-P7-8", "temporary_bank_failure", customer_id="CUST-GHOST")
        result = run_recovery_pipeline(txn, customer=None)
        self.assertIsNotNone(result.simulation)


if __name__ == "__main__":
    unittest.main(verbosity=2)
