"""
Phase 6 tests. Run with:

    python3 -m unittest tests.test_phase6 -v
"""
import ast
import copy
import inspect
import unittest

from recoverx.models import Customer, Transaction
from recoverx.risk_engine import assess_risk
from recoverx.diagnosis import diagnose
from recoverx.decision import decide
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
)
from recoverx.policy import evaluate_policy
from recoverx.policy.engine import PolicyDecision, ALLOW, BLOCK, MODIFY, ESCALATE
from recoverx.simulator import simulate, SimulationResult, SUCCESS, FAILED, SKIPPED, BLOCKED
from recoverx.simulator import simulator as simulator_module


def make_txn(txn_id, failure_reason=None, status="failed", retry_count=0, amount=3000, customer_id="CUST-X", payment_method="card"):
    return Transaction(
        transaction_id=txn_id, customer_id=customer_id, amount=amount,
        payment_method=payment_method, status=status,
        failure_reason=failure_reason, retry_count=retry_count,
    )


def forced_decision(txn, action, confidence=0.9, probability=0.7, cost=5.0):
    expected_recovery = round(txn.amount * probability, 2)
    return DecisionResult(
        transaction_id=txn.transaction_id, recommended_action=action,
        recovery_probability=probability, expected_recovery=expected_recovery,
        intervention_cost=cost, expected_net_recovery=round(expected_recovery - cost, 2),
        confidence=confidence, reason="forced for test", alternatives=[],
    )


def forced_policy(txn, decision, final_action, allowed, decision_flag=ALLOW, modified=False):
    return PolicyDecision(
        transaction_id=txn.transaction_id, decision=decision_flag,
        requested_action=decision.recommended_action, final_action=final_action,
        allowed=allowed, policy_reasons=["forced for test"], blocked_rules=[],
        modified=modified, escalation_required=(decision_flag == ESCALATE),
    )


def full_pipeline(txn, customer=None):
    risk = assess_risk(txn, customer)
    diagnosis = diagnose(txn, customer, risk)
    decision = decide(txn, diagnosis, customer, risk)
    policy = evaluate_policy(txn, decision, customer, diagnosis, risk)
    result = simulate(policy, txn, customer, decision)
    return risk, diagnosis, decision, policy, result


class TestPhase6Simulator(unittest.TestCase):
    def test_01_allowed_retry_payment_simulates(self) -> None:
        customer = Customer(customer_id="CUST-1", previous_successes=8, previous_failures=1)
        txn = make_txn("TXN-S1", "temporary_bank_failure", customer_id="CUST-1")
        _, _, decision, policy, result = full_pipeline(txn, customer)
        self.assertEqual(policy.final_action, RETRY_PAYMENT)
        self.assertIn(result.status, {SUCCESS, FAILED})  # a real attempt was simulated, not skipped

    def test_02_blocked_retry_payment_does_not_execute(self) -> None:
        customer = Customer(customer_id="CUST-2")
        txn = make_txn("TXN-S2", "temporary_bank_failure", retry_count=3, customer_id="CUST-2")
        decision = forced_decision(txn, RETRY_PAYMENT)
        # force a policy that still names RETRY_PAYMENT as final_action but disallows it —
        # defense-in-depth: the simulator itself must refuse to run it.
        policy = forced_policy(txn, decision, final_action=RETRY_PAYMENT, allowed=False, decision_flag=BLOCK)
        result = simulate(policy, txn, customer, decision)
        self.assertEqual(result.status, BLOCKED)
        self.assertFalse(result.success)
        self.assertEqual(result.simulated_recovery_amount, 0.0)

    def test_03_policy_escalate_no_automated_recovery(self) -> None:
        customer = Customer(customer_id="CUST-3", previous_successes=8, previous_failures=1)
        txn = make_txn("TXN-S3", "temporary_bank_failure", amount=75000, customer_id="CUST-3")
        _, _, decision, policy, result = full_pipeline(txn, customer)
        self.assertEqual(policy.decision, ESCALATE)
        self.assertEqual(result.action, ESCALATE_TO_HUMAN)
        self.assertEqual(result.simulated_recovery_amount, 0.0)

    def test_04_do_not_contact_no_customer_contact_simulated(self) -> None:
        customer = Customer(customer_id="CUST-4", opted_out=True)
        txn = make_txn("TXN-S4", "temporary_bank_failure", customer_id="CUST-4")
        _, _, decision, policy, result = full_pipeline(txn, customer)
        self.assertEqual(result.action, DO_NOT_CONTACT)
        self.assertEqual(result.status, SKIPPED)
        self.assertEqual(result.simulated_cost, 0.0)

    def test_05_no_action_safe_terminal_result(self) -> None:
        customer = Customer(customer_id="CUST-5")
        txn = Transaction(transaction_id="TXN-S5", customer_id="CUST-5", amount=1000, payment_method="card", status="success")
        _, _, decision, policy, result = full_pipeline(txn, customer)
        self.assertEqual(result.action, NO_ACTION)
        self.assertEqual(result.status, SKIPPED)
        self.assertEqual(result.simulated_recovery_amount, 0.0)

    def test_06_send_payment_link_generates_simulated_link_only(self) -> None:
        customer = Customer(customer_id="CUST-6")
        txn = make_txn("TXN-S6", "expired_payment_method", customer_id="CUST-6")
        _, _, decision, policy, result = full_pipeline(txn, customer)
        self.assertEqual(policy.final_action, SEND_PAYMENT_LINK)
        self.assertEqual(result.status, SUCCESS)
        self.assertEqual(result.simulated_recovery_amount, 0.0)
        self.assertIn("simulation://payment-link/", result.details.get("simulated_link", ""))

    def test_07_send_reminder_generated_not_sent(self) -> None:
        customer = Customer(customer_id="CUST-7", previous_successes=4, previous_failures=1)
        decision = None
        txn = make_txn("TXN-S7", "customer_abandoned", customer_id="CUST-7")
        forced = forced_decision(txn, SEND_REMINDER)
        policy = forced_policy(txn, forced, final_action=SEND_REMINDER, allowed=True)
        result = simulate(policy, txn, customer, forced)
        self.assertEqual(result.status, SUCCESS)
        self.assertIn("NOT actually sent", result.message)

    def test_08_offer_limited_incentive_simulated_only(self) -> None:
        customer = Customer(customer_id="CUST-8", previous_successes=4, previous_failures=1)
        txn = make_txn("TXN-S8", "customer_abandoned", amount=2000, customer_id="CUST-8")
        forced = forced_decision(txn, OFFER_LIMITED_INCENTIVE, cost=100.0)
        policy = forced_policy(txn, forced, final_action=OFFER_LIMITED_INCENTIVE, allowed=True)
        result = simulate(policy, txn, customer, forced)
        self.assertEqual(result.status, SUCCESS)
        self.assertEqual(result.simulated_recovery_amount, 0.0)
        self.assertGreater(result.simulated_cost, 0.0)

    def test_09_escalate_to_human_creates_simulated_task(self) -> None:
        customer = Customer(customer_id="CUST-9")
        txn = make_txn("TXN-S9", "never_seen_reason", customer_id="CUST-9")
        forced = forced_decision(txn, ESCALATE_TO_HUMAN)
        policy = forced_policy(txn, forced, final_action=ESCALATE_TO_HUMAN, allowed=False, decision_flag=ESCALATE)
        result = simulate(policy, txn, customer, forced)
        self.assertEqual(result.status, SUCCESS)
        self.assertIn("simulated_task_id", result.details)
        self.assertEqual(result.simulated_recovery_amount, 0.0)

    def test_10_wait_and_retry_simulated_deferred_action(self) -> None:
        customer = Customer(customer_id="CUST-10", previous_successes=6, previous_failures=1)
        txn = make_txn("TXN-S10", "bank_unavailable", customer_id="CUST-10")
        forced = forced_decision(txn, WAIT_AND_RETRY, probability=0.7)
        policy = forced_policy(txn, forced, final_action=WAIT_AND_RETRY, allowed=True)
        result = simulate(policy, txn, customer, forced)
        self.assertIn(result.status, {SUCCESS, FAILED})

    def test_11_determinism_same_input_twice(self) -> None:
        customer = Customer(customer_id="CUST-11", previous_successes=6, previous_failures=1)
        txn = make_txn("TXN-S11", "temporary_bank_failure", customer_id="CUST-11")
        forced = forced_decision(txn, RETRY_PAYMENT, probability=0.8)
        policy = forced_policy(txn, forced, final_action=RETRY_PAYMENT, allowed=True)
        result_a = simulate(policy, txn, customer, forced)
        result_b = simulate(policy, txn, customer, forced)
        self.assertEqual(result_a.status, result_b.status)
        self.assertEqual(result_a.success, result_b.success)
        self.assertEqual(result_a.simulated_recovery_amount, result_b.simulated_recovery_amount)
        self.assertEqual(result_a.simulated_cost, result_b.simulated_cost)
        self.assertEqual(result_a.simulation_id, result_b.simulation_id)
        self.assertEqual(result_a.message, result_b.message)

    def test_12_simulation_id_is_deterministic(self) -> None:
        customer = Customer(customer_id="CUST-12", previous_successes=6, previous_failures=1)
        txn = make_txn("TXN-S12", "temporary_bank_failure", customer_id="CUST-12")
        forced = forced_decision(txn, RETRY_PAYMENT, probability=0.8, cost=5.0)
        policy = forced_policy(txn, forced, final_action=RETRY_PAYMENT, allowed=True)
        result_a = simulate(policy, txn, customer, forced)
        result_b = simulate(policy, txn, customer, forced)
        self.assertEqual(result_a.simulation_id, result_b.simulation_id)
        self.assertTrue(result_a.simulation_id.startswith("SIM-"))

    def test_13_simulator_treats_policy_as_authoritative_not_decision(self) -> None:
        customer = Customer(customer_id="CUST-13", previous_successes=6, previous_failures=1)
        txn = make_txn("TXN-S13", "temporary_bank_failure", customer_id="CUST-13")
        decision = forced_decision(txn, RETRY_PAYMENT, probability=0.9)  # Decision wants RETRY_PAYMENT
        # But Policy overrides to ESCALATE_TO_HUMAN
        policy = forced_policy(txn, decision, final_action=ESCALATE_TO_HUMAN, allowed=False, decision_flag=ESCALATE)
        result = simulate(policy, txn, customer, decision)
        self.assertEqual(result.action, ESCALATE_TO_HUMAN)
        self.assertNotEqual(result.action, decision.recommended_action)

    def test_14_policy_modified_action_is_the_one_simulated(self) -> None:
        customer = Customer(customer_id="CUST-14", previous_successes=4, previous_failures=1)
        txn = make_txn("TXN-S14", "customer_abandoned", amount=2000, customer_id="CUST-14")
        decision = forced_decision(txn, OFFER_LIMITED_INCENTIVE, cost=2000 * 0.15)  # 15%, over the 5% cap
        policy = evaluate_policy(txn, decision, customer)  # real policy engine caps this via MODIFY
        self.assertEqual(policy.decision, MODIFY)
        result = simulate(policy, txn, customer, decision)
        self.assertEqual(result.action, OFFER_LIMITED_INCENTIVE)
        # simulated cost must reflect the policy cap (5%), not Decision's original 15% request
        self.assertAlmostEqual(result.simulated_cost, 2000 * 0.05, places=2)

    def test_15_blocked_action_produces_zero_simulated_recovery(self) -> None:
        customer = Customer(customer_id="CUST-15")
        txn = make_txn("TXN-S15", "temporary_bank_failure", retry_count=3, customer_id="CUST-15")
        decision = forced_decision(txn, RETRY_PAYMENT, probability=0.95)
        policy = forced_policy(txn, decision, final_action=RETRY_PAYMENT, allowed=False, decision_flag=BLOCK)
        result = simulate(policy, txn, customer, decision)
        self.assertEqual(result.simulated_recovery_amount, 0.0)

    def test_16_simulation_never_performs_network_calls(self) -> None:
        source = inspect.getsource(simulator_module)
        forbidden = ["requests.", "urllib.request", "socket.", "smtplib", "http.client"]
        for token in forbidden:
            self.assertNotIn(token, source)

    def test_17_simulator_does_not_access_database(self) -> None:
        tree = ast.parse(inspect.getsource(simulator_module))
        imported_modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_modules.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module)
        self.assertNotIn("sqlite3", imported_modules)
        self.assertFalse(any(m.startswith("recoverx.database") for m in imported_modules))

    def test_18_transaction_and_customer_not_mutated(self) -> None:
        customer = Customer(customer_id="CUST-18", previous_successes=3, previous_failures=1)
        txn = make_txn("TXN-S18", "temporary_bank_failure", customer_id="CUST-18")
        customer_before = copy.deepcopy(customer)
        txn_before = copy.deepcopy(txn)
        decision = forced_decision(txn, RETRY_PAYMENT)
        policy = forced_policy(txn, decision, final_action=RETRY_PAYMENT, allowed=True)
        simulate(policy, txn, customer, decision)
        self.assertEqual(customer, customer_before)
        self.assertEqual(txn, txn_before)

    def test_19_simulated_recovery_amount_never_negative(self) -> None:
        customer = Customer(customer_id="CUST-19")
        txn = make_txn("TXN-S19", "temporary_bank_failure", customer_id="CUST-19")
        decision = forced_decision(txn, RETRY_PAYMENT, probability=0.0)  # deterministically fails
        policy = forced_policy(txn, decision, final_action=RETRY_PAYMENT, allowed=True)
        result = simulate(policy, txn, customer, decision)
        self.assertGreaterEqual(result.simulated_recovery_amount, 0.0)

    def test_20_simulated_cost_never_negative(self) -> None:
        customer = Customer(customer_id="CUST-20")
        txn = make_txn("TXN-S20", "temporary_bank_failure", customer_id="CUST-20")
        decision = forced_decision(txn, RETRY_PAYMENT, cost=0.0)
        policy = forced_policy(txn, decision, final_action=RETRY_PAYMENT, allowed=True)
        result = simulate(policy, txn, customer, decision)
        self.assertGreaterEqual(result.simulated_cost, 0.0)

    def test_21_success_message_explicitly_labeled_as_simulated(self) -> None:
        customer = Customer(customer_id="CUST-21", previous_successes=8, previous_failures=1)
        txn = make_txn("TXN-S21", "temporary_bank_failure", customer_id="CUST-21")
        decision = forced_decision(txn, RETRY_PAYMENT, probability=0.9)
        policy = forced_policy(txn, decision, final_action=RETRY_PAYMENT, allowed=True)
        result = simulate(policy, txn, customer, decision)
        self.assertTrue(result.success)
        self.assertIn("SIMULATED", result.message)
        self.assertNotIn("was recovered.", result.message)  # never phrased as a real-world fact

    def test_22_same_policy_approved_action_reproducible(self) -> None:
        customer = Customer(customer_id="CUST-22", previous_successes=2, previous_failures=5)
        txn = make_txn("TXN-S22", "invalid_payment_details", customer_id="CUST-22")
        _, _, decision_a, policy_a, result_a = full_pipeline(txn, customer)
        _, _, decision_b, policy_b, result_b = full_pipeline(txn, customer)
        self.assertEqual(result_a.action, result_b.action)
        self.assertEqual(result_a.status, result_b.status)
        self.assertEqual(result_a.simulated_recovery_amount, result_b.simulated_recovery_amount)
        self.assertEqual(result_a.simulation_id, result_b.simulation_id)


class TestPhase6EdgeCases(unittest.TestCase):
    def test_zero_amount_rejected_at_model_layer(self) -> None:
        with self.assertRaises(ValueError):
            make_txn("TXN-E1", "temporary_bank_failure", amount=0)

    def test_very_high_amount_handled_safely(self) -> None:
        customer = Customer(customer_id="CUST-E2", previous_successes=5, previous_failures=1)
        txn = make_txn("TXN-E2", "temporary_bank_failure", amount=50_000_000, customer_id="CUST-E2")
        _, _, decision, policy, result = full_pipeline(txn, customer)
        self.assertGreaterEqual(result.simulated_recovery_amount, 0.0)

    def test_already_successful_transaction_handled_safely(self) -> None:
        customer = Customer(customer_id="CUST-E3")
        txn = Transaction(transaction_id="TXN-E3", customer_id="CUST-E3", amount=500, payment_method="card", status="success")
        _, _, decision, policy, result = full_pipeline(txn, customer)
        self.assertEqual(result.status, SKIPPED)

    def test_blocked_policy_decision_handled_safely(self) -> None:
        customer = Customer(customer_id="CUST-E4")
        txn = make_txn("TXN-E4", "temporary_bank_failure", retry_count=3, customer_id="CUST-E4")
        decision = forced_decision(txn, RETRY_PAYMENT)
        policy = forced_policy(txn, decision, final_action=RETRY_PAYMENT, allowed=False, decision_flag=BLOCK)
        result = simulate(policy, txn, customer, decision)
        self.assertEqual(result.status, BLOCKED)

    def test_escalated_policy_decision_handled_safely(self) -> None:
        customer = Customer(customer_id="CUST-E5", previous_successes=5, previous_failures=1)
        txn = make_txn("TXN-E5", "temporary_bank_failure", amount=75000, customer_id="CUST-E5")
        decision = forced_decision(txn, RETRY_PAYMENT)
        policy = forced_policy(txn, decision, final_action=ESCALATE_TO_HUMAN, allowed=False, decision_flag=ESCALATE)
        result = simulate(policy, txn, customer, decision)
        self.assertEqual(result.action, ESCALATE_TO_HUMAN)
        self.assertEqual(result.status, SUCCESS)  # escalation task creation itself "succeeds"

    def test_missing_customer_handled_safely(self) -> None:
        txn = make_txn("TXN-E6", "temporary_bank_failure", customer_id="CUST-GHOST")
        decision = forced_decision(txn, RETRY_PAYMENT)
        policy = forced_policy(txn, decision, final_action=RETRY_PAYMENT, allowed=True)
        result = simulate(policy, txn, customer=None, decision=decision)
        self.assertIn(result.status, {SUCCESS, FAILED})

    def test_missing_optional_risk_assessment_not_needed_by_simulator(self) -> None:
        # simulate() doesn't take risk_assessment at all -- confirm it isn't required
        sig = inspect.signature(simulator_module.simulate)
        self.assertNotIn("risk_assessment", sig.parameters)

    def test_unknown_invalid_action_handled_safely(self) -> None:
        customer = Customer(customer_id="CUST-E7")
        txn = make_txn("TXN-E7", "temporary_bank_failure", customer_id="CUST-E7")
        decision = forced_decision(txn, RETRY_PAYMENT)
        policy = forced_policy(txn, decision, final_action="NOT_A_REAL_ACTION", allowed=True)
        result = simulate(policy, txn, customer, decision)
        self.assertEqual(result.status, BLOCKED)
        self.assertFalse(result.success)

    def test_policy_modified_action_handled_safely(self) -> None:
        customer = Customer(customer_id="CUST-E8", previous_successes=4, previous_failures=1)
        txn = make_txn("TXN-E8", "customer_abandoned", amount=2000, customer_id="CUST-E8")
        decision = forced_decision(txn, OFFER_LIMITED_INCENTIVE, cost=2000 * 0.2)
        policy = evaluate_policy(txn, decision, customer)
        result = simulate(policy, txn, customer, decision)
        self.assertEqual(result.status, SUCCESS)
        self.assertLessEqual(result.simulated_cost, 2000 * 0.05 + 0.01)

    def test_maximum_retry_count_handled_safely(self) -> None:
        customer = Customer(customer_id="CUST-E9", previous_successes=1, previous_failures=5)
        txn = make_txn("TXN-E9", "temporary_bank_failure", retry_count=50, customer_id="CUST-E9")
        _, _, decision, policy, result = full_pipeline(txn, customer)
        self.assertGreaterEqual(result.simulated_recovery_amount, 0.0)

    def test_do_not_contact_edge_case(self) -> None:
        customer = Customer(customer_id="CUST-E10", opted_out=True)
        txn = make_txn("TXN-E10", "expired_payment_method", customer_id="CUST-E10")
        _, _, decision, policy, result = full_pipeline(txn, customer)
        self.assertEqual(result.status, SKIPPED)

    def test_no_action_edge_case(self) -> None:
        customer = Customer(customer_id="CUST-E11")
        txn = Transaction(transaction_id="TXN-E11", customer_id="CUST-E11", amount=100, payment_method="card", status="success")
        _, _, decision, policy, result = full_pipeline(txn, customer)
        self.assertEqual(result.status, SKIPPED)


if __name__ == "__main__":
    unittest.main(verbosity=2)
