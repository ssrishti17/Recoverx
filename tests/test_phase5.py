"""
Phase 5 tests. Run with:

    python3 -m unittest tests.test_phase5 -v
"""
import ast
import copy
import inspect
import unittest

from recoverx.models import Customer, Transaction
from recoverx.risk_engine import assess_risk
from recoverx.diagnosis import diagnose
from recoverx.diagnosis.engine import DiagnosisResult
from recoverx.decision import decide
from recoverx.decision.engine import DecisionResult
from recoverx.policy import engine as policy_engine
from recoverx.policy import (
    evaluate_policy,
    ALLOW,
    BLOCK,
    MODIFY,
    ESCALATE,
    MAX_AUTOMATED_RETRIES,
    HIGH_VALUE_THRESHOLD,
    LOW_CONFIDENCE_THRESHOLD,
    MAX_INCENTIVE_PERCENT,
)
from recoverx.decision.engine import (
    RETRY_PAYMENT,
    WAIT_AND_RETRY,
    SEND_PAYMENT_LINK,
    SEND_REMINDER,
    OFFER_LIMITED_INCENTIVE,
    ESCALATE_TO_HUMAN,
    DO_NOT_CONTACT,
    NO_ACTION,
)


def make_txn(txn_id, failure_reason=None, status="failed", retry_count=0, amount=3000, customer_id="CUST-X", payment_method="card"):
    return Transaction(
        transaction_id=txn_id, customer_id=customer_id, amount=amount,
        payment_method=payment_method, status=status,
        failure_reason=failure_reason, retry_count=retry_count,
    )


def forced_decision(txn, action, confidence=0.9, probability=0.7, cost=None, action_catalogue_cost=5.0):
    if cost is None:
        cost = round(txn.amount * MAX_INCENTIVE_PERCENT, 2) if action == OFFER_LIMITED_INCENTIVE else action_catalogue_cost
    expected_recovery = round(txn.amount * probability, 2)
    return DecisionResult(
        transaction_id=txn.transaction_id,
        recommended_action=action,
        recovery_probability=probability,
        expected_recovery=expected_recovery,
        intervention_cost=cost,
        expected_net_recovery=round(expected_recovery - cost, 2),
        confidence=confidence,
        reason="forced for test",
        alternatives=[],
    )


def full_pipeline(txn, customer=None):
    risk = assess_risk(txn, customer)
    diagnosis = diagnose(txn, customer, risk)
    decision = decide(txn, diagnosis, customer, risk)
    policy = evaluate_policy(txn, decision, customer, diagnosis, risk)
    return risk, diagnosis, decision, policy


class TestPhase5PolicyEngine(unittest.TestCase):
    def test_01_normal_retry_within_policy_is_allowed(self) -> None:
        customer = Customer(customer_id="CUST-1", previous_successes=8, previous_failures=1)
        txn = make_txn("TXN-P1", "temporary_bank_failure", retry_count=0, customer_id="CUST-1")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer)
        self.assertEqual(policy.decision, ALLOW)
        self.assertTrue(policy.allowed)
        self.assertEqual(policy.final_action, RETRY_PAYMENT)

    def test_02_retry_at_maximum_is_blocked(self) -> None:
        customer = Customer(customer_id="CUST-2")
        txn = make_txn("TXN-P2", "temporary_bank_failure", retry_count=MAX_AUTOMATED_RETRIES, customer_id="CUST-2")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer)
        self.assertEqual(policy.decision, BLOCK)
        self.assertFalse(policy.allowed)
        self.assertIn("MAX_AUTOMATED_RETRIES", policy.blocked_rules)

    def test_03_opted_out_customer_send_payment_link_blocked(self) -> None:
        customer = Customer(customer_id="CUST-3", opted_out=True)
        txn = make_txn("TXN-P3", "expired_payment_method", customer_id="CUST-3")
        decision = forced_decision(txn, SEND_PAYMENT_LINK, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer)
        self.assertFalse(policy.allowed)
        self.assertIn("OPT_OUT_PROTECTION", policy.blocked_rules)

    def test_04_opted_out_customer_send_reminder_blocked(self) -> None:
        customer = Customer(customer_id="CUST-4", opted_out=True)
        txn = make_txn("TXN-P4", "customer_abandoned", customer_id="CUST-4")
        decision = forced_decision(txn, SEND_REMINDER, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer)
        self.assertFalse(policy.allowed)
        self.assertIn("OPT_OUT_PROTECTION", policy.blocked_rules)

    def test_05_high_value_automated_action_requires_escalation(self) -> None:
        customer = Customer(customer_id="CUST-5", previous_successes=5, previous_failures=1)
        txn = make_txn("TXN-P5", "temporary_bank_failure", amount=HIGH_VALUE_THRESHOLD, customer_id="CUST-5")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer)
        self.assertEqual(policy.decision, ESCALATE)
        self.assertFalse(policy.allowed)
        self.assertTrue(policy.escalation_required)

    def test_06_low_confidence_decision_escalates(self) -> None:
        customer = Customer(customer_id="CUST-6")
        txn = make_txn("TXN-P6", "temporary_bank_failure", customer_id="CUST-6")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.2)
        policy = evaluate_policy(txn, decision, customer)
        self.assertEqual(policy.decision, ESCALATE)
        self.assertFalse(policy.allowed)

    def test_07_incentive_within_limit_is_allowed(self) -> None:
        customer = Customer(customer_id="CUST-7", previous_successes=4, previous_failures=1)
        txn = make_txn("TXN-P7", "customer_abandoned", amount=2000, customer_id="CUST-7")
        decision = forced_decision(txn, OFFER_LIMITED_INCENTIVE, confidence=0.9, cost=round(2000 * MAX_INCENTIVE_PERCENT, 2))
        policy = evaluate_policy(txn, decision, customer)
        self.assertEqual(policy.decision, ALLOW)
        self.assertTrue(policy.allowed)

    def test_08_incentive_above_limit_is_modified(self) -> None:
        customer = Customer(customer_id="CUST-8", previous_successes=4, previous_failures=1)
        txn = make_txn("TXN-P8", "customer_abandoned", amount=2000, customer_id="CUST-8")
        decision = forced_decision(txn, OFFER_LIMITED_INCENTIVE, confidence=0.9, cost=2000 * 0.15)  # 15% > 5% max
        policy = evaluate_policy(txn, decision, customer)
        self.assertIn(policy.decision, {MODIFY, BLOCK})
        self.assertTrue(policy.modified or not policy.allowed)

    def test_09_already_successful_transaction_recovery_action_blocked(self) -> None:
        customer = Customer(customer_id="CUST-9")
        txn = Transaction(transaction_id="TXN-P9", customer_id="CUST-9", amount=2000, payment_method="card", status="success")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer)
        self.assertFalse(policy.allowed)
        self.assertIn("ALREADY_SUCCESSFUL", policy.blocked_rules)
        self.assertEqual(policy.final_action, NO_ACTION)

    def test_10_do_not_contact_recommendation_preserved(self) -> None:
        customer = Customer(customer_id="CUST-10")
        txn = make_txn("TXN-P10", "temporary_bank_failure", customer_id="CUST-10")
        decision = forced_decision(txn, DO_NOT_CONTACT, confidence=0.9, cost=0.0, probability=0.0)
        policy = evaluate_policy(txn, decision, customer)
        self.assertEqual(policy.final_action, DO_NOT_CONTACT)
        self.assertTrue(policy.allowed)

    def test_11_unknown_diagnosis_low_confidence_escalates_safely(self) -> None:
        customer = Customer(customer_id="CUST-11")
        txn = make_txn("TXN-P11", "never_before_seen_reason", customer_id="CUST-11")
        risk, diagnosis, decision, policy = full_pipeline(txn, customer)
        self.assertEqual(diagnosis.root_cause, "UNKNOWN")
        # decision engine already escalates on low confidence; policy must not
        # override that with something more aggressive
        self.assertIn(policy.final_action, {ESCALATE_TO_HUMAN, DO_NOT_CONTACT})

    def test_12_invalid_action_is_blocked_safely(self) -> None:
        customer = Customer(customer_id="CUST-12")
        txn = make_txn("TXN-P12", "temporary_bank_failure", customer_id="CUST-12")
        decision = forced_decision(txn, "SOMETHING_NOT_IN_THE_CATALOGUE", confidence=0.9)
        policy = evaluate_policy(txn, decision, customer)
        self.assertEqual(policy.decision, BLOCK)
        self.assertFalse(policy.allowed)
        self.assertIn("INVALID_ACTION", policy.blocked_rules)

    def test_13_terminal_case_no_new_recovery_action(self) -> None:
        customer = Customer(customer_id="CUST-13")
        txn = Transaction(transaction_id="TXN-P13", customer_id="CUST-13", amount=1000, payment_method="card", status="success")
        diagnosis = diagnose(txn, customer)
        decision = forced_decision(txn, SEND_PAYMENT_LINK, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer, diagnosis)
        self.assertFalse(policy.allowed)
        self.assertEqual(policy.final_action, NO_ACTION)

    def test_14_same_inputs_twice_gives_identical_policy_result(self) -> None:
        customer = Customer(customer_id="CUST-14", previous_successes=5, previous_failures=1)
        txn = make_txn("TXN-P14", "temporary_bank_failure", customer_id="CUST-14")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.9)
        policy_a = evaluate_policy(txn, decision, customer)
        policy_b = evaluate_policy(txn, decision, customer)
        self.assertEqual(policy_a.decision, policy_b.decision)
        self.assertEqual(policy_a.final_action, policy_b.final_action)
        self.assertEqual(policy_a.allowed, policy_b.allowed)
        self.assertEqual(policy_a.policy_reasons, policy_b.policy_reasons)

    def test_15_policy_engine_does_not_access_database(self) -> None:
        tree = ast.parse(inspect.getsource(policy_engine))
        imported_modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_modules.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module)
        self.assertNotIn("sqlite3", imported_modules)
        self.assertFalse(any(m.startswith("recoverx.database") for m in imported_modules))

    def test_16_policy_engine_does_not_execute_external_actions(self) -> None:
        source = inspect.getsource(policy_engine)
        forbidden_calls = ["requests.post", "requests.get", "smtplib", "Executor(", "simulator.", "urllib.request"]
        for token in forbidden_calls:
            self.assertNotIn(token, source)

    def test_17_safety_rules_override_high_expected_value(self) -> None:
        customer = Customer(customer_id="CUST-17")
        txn = make_txn("TXN-P17", "temporary_bank_failure", retry_count=MAX_AUTOMATED_RETRIES, customer_id="CUST-17")
        # deliberately absurd expected net recovery — must still be blocked
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.99, probability=0.99, cost=1.0)
        self.assertGreater(decision.expected_net_recovery, 0)
        policy = evaluate_policy(txn, decision, customer)
        self.assertFalse(policy.allowed)
        self.assertIn("MAX_AUTOMATED_RETRIES", policy.blocked_rules)

    def test_18_policy_does_not_mutate_input_data(self) -> None:
        customer = Customer(customer_id="CUST-18", previous_successes=3, previous_failures=1)
        txn = make_txn("TXN-P18", "temporary_bank_failure", retry_count=1, customer_id="CUST-18")
        customer_before = copy.deepcopy(customer)
        txn_before = copy.deepcopy(txn)
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.9)
        evaluate_policy(txn, decision, customer)
        self.assertEqual(customer, customer_before)
        self.assertEqual(txn, txn_before)


class TestPhase5EdgeCases(unittest.TestCase):
    def test_retry_count_zero_allows_retry(self) -> None:
        customer = Customer(customer_id="CUST-E1")
        txn = make_txn("TXN-E1", "temporary_bank_failure", retry_count=0, customer_id="CUST-E1")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer)
        self.assertTrue(policy.allowed)

    def test_retry_count_one_below_max_allows_retry(self) -> None:
        customer = Customer(customer_id="CUST-E2")
        txn = make_txn("TXN-E2", "temporary_bank_failure", retry_count=MAX_AUTOMATED_RETRIES - 1, customer_id="CUST-E2")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer)
        self.assertTrue(policy.allowed)

    def test_retry_count_at_max_blocks_retry(self) -> None:
        customer = Customer(customer_id="CUST-E3")
        txn = make_txn("TXN-E3", "temporary_bank_failure", retry_count=MAX_AUTOMATED_RETRIES, customer_id="CUST-E3")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer)
        self.assertFalse(policy.allowed)

    def test_retry_count_above_max_blocks_retry(self) -> None:
        customer = Customer(customer_id="CUST-E4")
        txn = make_txn("TXN-E4", "temporary_bank_failure", retry_count=MAX_AUTOMATED_RETRIES + 5, customer_id="CUST-E4")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer)
        self.assertFalse(policy.allowed)

    def test_amount_exactly_at_high_value_threshold_escalates(self) -> None:
        customer = Customer(customer_id="CUST-E5")
        txn = make_txn("TXN-E5", "temporary_bank_failure", amount=HIGH_VALUE_THRESHOLD, customer_id="CUST-E5")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer)
        self.assertEqual(policy.decision, ESCALATE)

    def test_amount_just_above_high_value_threshold_escalates(self) -> None:
        customer = Customer(customer_id="CUST-E6")
        txn = make_txn("TXN-E6", "temporary_bank_failure", amount=HIGH_VALUE_THRESHOLD + 1, customer_id="CUST-E6")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer)
        self.assertEqual(policy.decision, ESCALATE)

    def test_amount_far_above_high_value_threshold_escalates(self) -> None:
        customer = Customer(customer_id="CUST-E7")
        txn = make_txn("TXN-E7", "temporary_bank_failure", amount=HIGH_VALUE_THRESHOLD * 20, customer_id="CUST-E7")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer)
        self.assertEqual(policy.decision, ESCALATE)

    def test_incentive_exactly_at_maximum_is_allowed(self) -> None:
        customer = Customer(customer_id="CUST-E8")
        txn = make_txn("TXN-E8", "customer_abandoned", amount=2000, customer_id="CUST-E8")
        decision = forced_decision(txn, OFFER_LIMITED_INCENTIVE, confidence=0.9, cost=2000 * MAX_INCENTIVE_PERCENT)
        policy = evaluate_policy(txn, decision, customer)
        self.assertTrue(policy.allowed)
        self.assertNotEqual(policy.decision, MODIFY)

    def test_incentive_just_above_maximum_is_modified_or_blocked(self) -> None:
        customer = Customer(customer_id="CUST-E9")
        txn = make_txn("TXN-E9", "customer_abandoned", amount=2000, customer_id="CUST-E9")
        decision = forced_decision(txn, OFFER_LIMITED_INCENTIVE, confidence=0.9, cost=2000 * (MAX_INCENTIVE_PERCENT + 0.001))
        policy = evaluate_policy(txn, decision, customer)
        self.assertIn(policy.decision, {MODIFY, BLOCK})

    def test_confidence_exactly_at_threshold_does_not_escalate(self) -> None:
        customer = Customer(customer_id="CUST-E10", previous_successes=5, previous_failures=1)
        txn = make_txn("TXN-E10", "temporary_bank_failure", customer_id="CUST-E10")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=LOW_CONFIDENCE_THRESHOLD)
        policy = evaluate_policy(txn, decision, customer)
        self.assertNotEqual(policy.decision, ESCALATE)

    def test_confidence_just_below_threshold_escalates(self) -> None:
        customer = Customer(customer_id="CUST-E11", previous_successes=5, previous_failures=1)
        txn = make_txn("TXN-E11", "temporary_bank_failure", customer_id="CUST-E11")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=LOW_CONFIDENCE_THRESHOLD - 0.01)
        policy = evaluate_policy(txn, decision, customer)
        self.assertEqual(policy.decision, ESCALATE)

    def test_missing_customer_handled_safely(self) -> None:
        txn = make_txn("TXN-E12", "temporary_bank_failure", customer_id="CUST-GHOST")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer=None)
        self.assertTrue(policy.allowed)

    def test_missing_diagnosis_handled_safely(self) -> None:
        customer = Customer(customer_id="CUST-E13")
        txn = make_txn("TXN-E13", "temporary_bank_failure", customer_id="CUST-E13")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer, diagnosis=None)
        self.assertTrue(policy.allowed)

    def test_missing_risk_assessment_handled_safely(self) -> None:
        customer = Customer(customer_id="CUST-E14")
        txn = make_txn("TXN-E14", "temporary_bank_failure", customer_id="CUST-E14")
        decision = forced_decision(txn, RETRY_PAYMENT, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer, risk_assessment=None)
        self.assertTrue(policy.allowed)

    def test_unknown_action_handled_safely(self) -> None:
        customer = Customer(customer_id="CUST-E15")
        txn = make_txn("TXN-E15", "temporary_bank_failure", customer_id="CUST-E15")
        decision = forced_decision(txn, "TOTALLY_MADE_UP_ACTION", confidence=0.9)
        policy = evaluate_policy(txn, decision, customer)
        self.assertFalse(policy.allowed)

    def test_successful_transaction_handled_safely(self) -> None:
        customer = Customer(customer_id="CUST-E16")
        txn = Transaction(transaction_id="TXN-E16", customer_id="CUST-E16", amount=500, payment_method="card", status="success")
        decision = forced_decision(txn, NO_ACTION, confidence=1.0, probability=0.0, cost=0.0)
        policy = evaluate_policy(txn, decision, customer)
        self.assertTrue(policy.allowed)
        self.assertEqual(policy.final_action, NO_ACTION)

    def test_terminal_case_handled_safely(self) -> None:
        customer = Customer(customer_id="CUST-E17")
        txn = Transaction(transaction_id="TXN-E17", customer_id="CUST-E17", amount=500, payment_method="card", status="success")
        diagnosis = diagnose(txn, customer)
        decision = forced_decision(txn, WAIT_AND_RETRY, confidence=0.9)
        policy = evaluate_policy(txn, decision, customer, diagnosis)
        self.assertFalse(policy.allowed)


if __name__ == "__main__":
    unittest.main(verbosity=2)
