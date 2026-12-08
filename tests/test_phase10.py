"""
Phase 10 tests. Pure Python, no framework dependency. Run with:

    python3 -m unittest tests.test_phase10 -v
"""
import ast
import inspect
import unittest

from recoverx.models import Customer, Transaction
from recoverx.api.pipeline import run_recovery_pipeline
from recoverx.approval import HumanApprovalDecision, apply_human_approval, HUMAN_REJECTED
from recoverx.approval import engine as approval_engine
from recoverx.decision.engine import RETRY_PAYMENT, DO_NOT_CONTACT
from recoverx.policy.engine import ALLOW, BLOCK


def high_value_case(customer_id="CUST-HV", amount=80000, retry_count=0):
    customer = Customer(customer_id=customer_id, previous_successes=8, previous_failures=1)
    txn = Transaction(
        transaction_id=f"TXN-{customer_id}", customer_id=customer_id, amount=amount,
        payment_method="card", status="failed",
        failure_reason="temporary_bank_failure", retry_count=retry_count,
    )
    result = run_recovery_pipeline(txn, customer)
    return txn, customer, result


def normal_case(customer_id="CUST-NORMAL"):
    customer = Customer(customer_id=customer_id, previous_successes=8, previous_failures=1)
    txn = Transaction(
        transaction_id=f"TXN-{customer_id}", customer_id=customer_id, amount=2000,
        payment_method="card", status="failed",
        failure_reason="temporary_bank_failure", retry_count=0,
    )
    result = run_recovery_pipeline(txn, customer)
    return txn, customer, result


class TestPhase10ApprovalEngine(unittest.TestCase):
    def test_escalated_case_is_a_valid_approval_target(self) -> None:
        txn, customer, result = high_value_case()
        self.assertTrue(result.policy.escalation_required)
        self.assertEqual(result.policy.decision, "ESCALATE")

    def test_approval_uses_original_decision_recommendation(self) -> None:
        txn, customer, result = high_value_case()
        original_recommendation = result.decision.recommended_action
        approval = HumanApprovalDecision(approver="ops-lead", approved=True, reason="verified with customer")
        updated = apply_human_approval(result, txn, customer, approval)
        self.assertEqual(updated.policy.final_action, original_recommendation)
        self.assertEqual(updated.policy.decision, ALLOW)
        self.assertTrue(updated.policy.allowed)
        self.assertFalse(updated.policy.escalation_required)

    def test_approval_actually_simulates_the_approved_action(self) -> None:
        txn, customer, result = high_value_case()
        approval = HumanApprovalDecision(approver="ops-lead", approved=True)
        updated = apply_human_approval(result, txn, customer, approval)
        self.assertEqual(updated.simulation.action, result.decision.recommended_action)
        # a real action was simulated, not skipped/blocked
        self.assertIn(updated.simulation.status, {"SUCCESS", "FAILED"})

    def test_rejection_results_in_do_not_contact(self) -> None:
        txn, customer, result = high_value_case()
        approval = HumanApprovalDecision(approver="ops-lead", approved=False, reason="looks fraudulent")
        updated = apply_human_approval(result, txn, customer, approval)
        self.assertEqual(updated.policy.final_action, DO_NOT_CONTACT)
        self.assertEqual(updated.policy.decision, BLOCK)
        self.assertFalse(updated.policy.allowed)
        self.assertIn(HUMAN_REJECTED, updated.policy.blocked_rules)
        self.assertEqual(updated.simulation.status, "SKIPPED")

    def test_rejection_reason_recorded_in_policy_reasons(self) -> None:
        txn, customer, result = high_value_case()
        approval = HumanApprovalDecision(approver="ops-lead", approved=False, reason="looks fraudulent")
        updated = apply_human_approval(result, txn, customer, approval)
        self.assertTrue(any("looks fraudulent" in r for r in updated.policy.policy_reasons))
        self.assertTrue(any("ops-lead" in r for r in updated.policy.policy_reasons))

    def test_non_escalated_case_cannot_be_approved(self) -> None:
        txn, customer, result = normal_case()
        self.assertFalse(result.policy.escalation_required)
        approval = HumanApprovalDecision(approver="ops-lead", approved=True)
        with self.assertRaises(ValueError):
            apply_human_approval(result, txn, customer, approval)

    def test_blocked_case_cannot_be_approved(self) -> None:
        # opted-out customer -> BLOCK, not ESCALATE -- hard safety rule, not overridable
        customer = Customer(customer_id="CUST-OPTOUT", opted_out=True)
        txn = Transaction(
            transaction_id="TXN-OPTOUT", customer_id="CUST-OPTOUT", amount=2000,
            payment_method="card", status="failed",
            failure_reason="temporary_bank_failure",
        )
        result = run_recovery_pipeline(txn, customer)
        self.assertFalse(result.policy.escalation_required)
        approval = HumanApprovalDecision(approver="ops-lead", approved=True)
        with self.assertRaises(ValueError):
            apply_human_approval(result, txn, customer, approval)

    def test_risk_diagnosis_decision_unchanged_by_approval(self) -> None:
        txn, customer, result = high_value_case()
        approval = HumanApprovalDecision(approver="ops-lead", approved=True)
        updated = apply_human_approval(result, txn, customer, approval)
        self.assertEqual(updated.risk, result.risk)
        self.assertEqual(updated.diagnosis, result.diagnosis)
        self.assertEqual(updated.decision, result.decision)

    def test_original_pipeline_result_not_mutated(self) -> None:
        txn, customer, result = high_value_case()
        original_policy_decision = result.policy.decision
        original_simulation_status = result.simulation.status
        approval = HumanApprovalDecision(approver="ops-lead", approved=True)
        apply_human_approval(result, txn, customer, approval)
        self.assertEqual(result.policy.decision, original_policy_decision)
        self.assertEqual(result.simulation.status, original_simulation_status)

    def test_deterministic_same_approval_twice(self) -> None:
        txn, customer, result = high_value_case()
        approval = HumanApprovalDecision(approver="ops-lead", approved=True)
        updated_a = apply_human_approval(result, txn, customer, approval)
        updated_b = apply_human_approval(result, txn, customer, approval)
        self.assertEqual(updated_a.simulation.simulation_id, updated_b.simulation.simulation_id)
        self.assertEqual(updated_a.policy.final_action, updated_b.policy.final_action)

    def test_invalid_approval_data_rejected(self) -> None:
        with self.assertRaises(ValueError):
            HumanApprovalDecision(approver="", approved=True)  # empty approver

    def test_missing_customer_handled_safely(self) -> None:
        customer = Customer(customer_id="CUST-NC", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-NC", customer_id="CUST-NC", amount=90000,
            payment_method="card", status="failed",
            failure_reason="temporary_bank_failure",
        )
        result = run_recovery_pipeline(txn, customer)
        self.assertTrue(result.policy.escalation_required)
        approval = HumanApprovalDecision(approver="ops-lead", approved=True)
        updated = apply_human_approval(result, txn, customer=None, approval=approval)
        self.assertTrue(updated.policy.allowed)

    def test_approval_engine_does_not_modify_policy_or_simulator_source(self) -> None:
        # mechanical proof: this module contains no rule logic duplicated from
        # policy/engine.py or simulator/simulator.py -- it only constructs a
        # PolicyDecision object and calls the existing simulate() function.
        source = inspect.getsource(approval_engine)
        tree = ast.parse(source)
        called_names = {
            getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
        }
        self.assertIn("simulate", called_names)
        for forbidden in ["HIGH_VALUE_THRESHOLD =", "MAX_AUTOMATED_RETRIES =", "MAX_CONTACT_ATTEMPTS ="]:
            self.assertNotIn(forbidden, source)

    def test_approval_engine_does_not_access_database(self) -> None:
        tree = ast.parse(inspect.getsource(approval_engine))
        imported_modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_modules.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module)
        self.assertNotIn("sqlite3", imported_modules)
        self.assertFalse(any(m.startswith("recoverx.database") for m in imported_modules))


if __name__ == "__main__":
    unittest.main(verbosity=2)
