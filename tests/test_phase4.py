"""
Phase 4 tests. Run with:

    python3 -m unittest tests.test_phase4 -v
"""
import ast
import dataclasses
import inspect
import unittest

from recoverx.models import Customer, Transaction
from recoverx.risk_engine import assess_risk
from recoverx.diagnosis import diagnose
from recoverx.decision import engine as decision_engine
from recoverx.decision import (
    decide,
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


def make_txn(txn_id, failure_reason, status="failed", retry_count=0, amount=3000, customer_id="CUST-X", payment_method="card"):
    return Transaction(
        transaction_id=txn_id,
        customer_id=customer_id,
        amount=amount,
        payment_method=payment_method,
        status=status,
        failure_reason=failure_reason,
        retry_count=retry_count,
    )


def full_pipeline(txn, customer=None):
    risk = assess_risk(txn, customer)
    diagnosis = diagnose(txn, customer, risk)
    decision = decide(txn, diagnosis, customer, risk)
    return risk, diagnosis, decision


class TestPhase4DecisionEngine(unittest.TestCase):
    def test_01_temporary_failure_strong_history_zero_retries(self) -> None:
        customer = Customer(customer_id="CUST-1", previous_successes=8, previous_failures=1)
        txn = make_txn("TXN-DE1", "temporary_bank_failure", customer_id="CUST-1")
        _, _, decision = full_pipeline(txn, customer)
        self.assertIn(decision.recommended_action, {RETRY_PAYMENT, WAIT_AND_RETRY})
        self.assertTrue(decision.reason)

    def test_02_expired_payment_method(self) -> None:
        customer = Customer(customer_id="CUST-2")
        txn = make_txn("TXN-DE2", "expired_payment_method", customer_id="CUST-2")
        _, _, decision = full_pipeline(txn, customer)
        self.assertEqual(decision.recommended_action, SEND_PAYMENT_LINK)

    def test_03_invalid_payment_details(self) -> None:
        customer = Customer(customer_id="CUST-3")
        txn = make_txn("TXN-DE3", "invalid_payment_details", customer_id="CUST-3")
        _, _, decision = full_pipeline(txn, customer)
        self.assertEqual(decision.recommended_action, SEND_PAYMENT_LINK)

    def test_04_bank_unavailable(self) -> None:
        customer = Customer(customer_id="CUST-4")
        txn = make_txn("TXN-DE4", "bank_unavailable", customer_id="CUST-4")
        _, _, decision = full_pipeline(txn, customer)
        self.assertIn(decision.recommended_action, {WAIT_AND_RETRY, RETRY_PAYMENT, ESCALATE_TO_HUMAN})

    def test_05_checkout_abandonment(self) -> None:
        customer = Customer(customer_id="CUST-5", previous_successes=4, previous_failures=1)
        txn = make_txn("TXN-DE5", "customer_abandoned", customer_id="CUST-5")
        _, _, decision = full_pipeline(txn, customer)
        self.assertIn(decision.recommended_action, {SEND_REMINDER, SEND_PAYMENT_LINK, OFFER_LIMITED_INCENTIVE})

    def test_06_opted_out_customer_gets_do_not_contact(self) -> None:
        customer = Customer(customer_id="CUST-6", opted_out=True)
        txn = make_txn("TXN-DE6", "temporary_bank_failure", customer_id="CUST-6")
        _, _, decision = full_pipeline(txn, customer)
        self.assertEqual(decision.recommended_action, DO_NOT_CONTACT)

    def test_07_repeated_failures_do_not_get_unlimited_retry(self) -> None:
        customer = Customer(customer_id="CUST-7", previous_successes=1, previous_failures=5)
        txn = make_txn("TXN-DE7", "temporary_bank_failure", retry_count=5, customer_id="CUST-7")
        _, _, decision = full_pipeline(txn, customer)
        self.assertNotEqual(decision.recommended_action, RETRY_PAYMENT)

    def test_08_very_low_diagnosis_confidence_escalates(self) -> None:
        # Force a low-confidence diagnosis: unrecognized reason + no customer + thin data
        customer = None
        txn = make_txn("TXN-DE8", "a_totally_unrecognized_failure_reason", customer_id="CUST-8")
        risk, diagnosis, decision = full_pipeline(txn, customer)
        self.assertLess(diagnosis.confidence, 0.5)
        self.assertEqual(decision.recommended_action, ESCALATE_TO_HUMAN)

    def test_09_already_successful_transaction_gets_no_action(self) -> None:
        customer = Customer(customer_id="CUST-9")
        txn = Transaction(
            transaction_id="TXN-DE9", customer_id="CUST-9", amount=2000,
            payment_method="card", status="success",
        )
        _, _, decision = full_pipeline(txn, customer)
        self.assertEqual(decision.recommended_action, NO_ACTION)

    def test_10_expected_recovery_formula_is_correct(self) -> None:
        customer = Customer(customer_id="CUST-10", previous_successes=5, previous_failures=1)
        txn = make_txn("TXN-DE10", "insufficient_funds", amount=4000, customer_id="CUST-10")
        _, _, decision = full_pipeline(txn, customer)
        expected = round(txn.amount * decision.recovery_probability, 2)
        self.assertEqual(decision.expected_recovery, expected)

    def test_11_expected_net_recovery_formula_is_correct(self) -> None:
        customer = Customer(customer_id="CUST-11", previous_successes=5, previous_failures=1)
        txn = make_txn("TXN-DE11", "insufficient_funds", amount=4000, customer_id="CUST-11")
        _, _, decision = full_pipeline(txn, customer)
        expected_net = round(decision.expected_recovery - decision.intervention_cost, 2)
        self.assertEqual(decision.expected_net_recovery, expected_net)

    def test_12_recovery_probability_always_between_0_and_1(self) -> None:
        customer = Customer(customer_id="CUST-12", previous_successes=0, previous_failures=20)
        txn = make_txn("TXN-DE12", "temporary_bank_failure", retry_count=50, customer_id="CUST-12")
        _, _, decision = full_pipeline(txn, customer)
        self.assertGreaterEqual(decision.recovery_probability, 0.0)
        self.assertLessEqual(decision.recovery_probability, 1.0)
        for alt in decision.alternatives:
            self.assertGreaterEqual(alt.recovery_probability, 0.0)
            self.assertLessEqual(alt.recovery_probability, 1.0)

    def test_13_same_input_twice_gives_identical_decision(self) -> None:
        customer = Customer(customer_id="CUST-13", previous_successes=6, previous_failures=2)
        txn = make_txn("TXN-DE13", "expired_payment_method", retry_count=1, customer_id="CUST-13")
        risk = assess_risk(txn, customer)
        diagnosis = diagnose(txn, customer, risk)
        decision_a = decide(txn, diagnosis, customer, risk)
        decision_b = decide(txn, diagnosis, customer, risk)
        self.assertEqual(decision_a.recommended_action, decision_b.recommended_action)
        self.assertEqual(decision_a.recovery_probability, decision_b.recovery_probability)
        self.assertEqual(decision_a.expected_net_recovery, decision_b.expected_net_recovery)
        self.assertEqual(decision_a.reason, decision_b.reason)

    def test_14_changing_root_cause_can_change_recommended_action(self) -> None:
        customer = Customer(customer_id="CUST-14", previous_successes=4, previous_failures=1)
        txn_a = make_txn("TXN-DE14A", "temporary_bank_failure", customer_id="CUST-14")
        txn_b = make_txn("TXN-DE14B", "expired_payment_method", customer_id="CUST-14")
        _, _, decision_a = full_pipeline(txn_a, customer)
        _, _, decision_b = full_pipeline(txn_b, customer)
        self.assertNotEqual(decision_a.recommended_action, decision_b.recommended_action)

    def test_15_changing_retry_count_influences_decision(self) -> None:
        customer = Customer(customer_id="CUST-15", previous_successes=4, previous_failures=1)
        txn_low_retry = make_txn("TXN-DE15A", "temporary_bank_failure", retry_count=0, customer_id="CUST-15")
        txn_high_retry = make_txn("TXN-DE15B", "temporary_bank_failure", retry_count=3, customer_id="CUST-15")
        _, _, decision_low = full_pipeline(txn_low_retry, customer)
        _, _, decision_high = full_pipeline(txn_high_retry, customer)
        # either the action changes, or (if it stays the same action) its
        # estimated probability/EV must reflect the extra retries
        changed_action = decision_low.recommended_action != decision_high.recommended_action
        changed_probability = decision_low.recovery_probability != decision_high.recovery_probability
        self.assertTrue(changed_action or changed_probability)

    def test_16_decision_engine_never_executes_an_action(self) -> None:
        source = inspect.getsource(decision_engine)
        forbidden_calls = ["execute(", "Executor(", "simulator.", "payment_gateway", "requests.post", "requests.get"]
        for token in forbidden_calls:
            self.assertNotIn(token, source)

    def test_17_decision_engine_does_not_access_database(self) -> None:
        tree = ast.parse(inspect.getsource(decision_engine))
        imported_modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_modules.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module)
        self.assertNotIn("sqlite3", imported_modules)
        self.assertFalse(any(m.startswith("recoverx.database") for m in imported_modules))

    def test_18_decision_result_never_contains_an_approval_field(self) -> None:
        field_names = {f.name for f in dataclasses.fields(DecisionResult)}
        forbidden = {"approved", "authorized", "approval", "is_approved", "authorization"}
        self.assertTrue(field_names.isdisjoint(forbidden), f"found forbidden field(s): {field_names & forbidden}")


class TestPhase4Comparison(unittest.TestCase):
    def test_comparison_three_scenarios_produce_meaningfully_different_results(self) -> None:
        customer_strong = Customer(customer_id="CUST-CMP-A", previous_successes=8, previous_failures=1)
        txn_a = make_txn("TXN-CMP-A", "temporary_bank_failure", retry_count=0, amount=5000, customer_id="CUST-CMP-A")

        customer_b = Customer(customer_id="CUST-CMP-B", previous_successes=3, previous_failures=1)
        txn_b = make_txn("TXN-CMP-B", "expired_payment_method", retry_count=0, amount=5000, customer_id="CUST-CMP-B")

        customer_weak = Customer(customer_id="CUST-CMP-C", previous_successes=0, previous_failures=6)
        txn_c = make_txn("TXN-CMP-C", "temporary_bank_failure", retry_count=4, amount=5000, customer_id="CUST-CMP-C")

        _, diag_a, dec_a = full_pipeline(txn_a, customer_strong)
        _, diag_b, dec_b = full_pipeline(txn_b, customer_b)
        _, diag_c, dec_c = full_pipeline(txn_c, customer_weak)

        actions = {dec_a.recommended_action, dec_b.recommended_action, dec_c.recommended_action}
        self.assertGreater(len(actions), 1, "scenarios should not all produce the same action")

        net_recoveries = {dec_a.expected_net_recovery, dec_b.expected_net_recovery, dec_c.expected_net_recovery}
        self.assertGreater(len(net_recoveries), 1, "scenarios should not all produce the same expected net recovery")


class TestPhase4EdgeCases(unittest.TestCase):
    def test_zero_amount_rejected_at_model_layer(self) -> None:
        with self.assertRaises(ValueError):
            make_txn("TXN-EDGE1", "temporary_bank_failure", amount=0)

    def test_invalid_negative_amount_rejected_at_model_layer(self) -> None:
        with self.assertRaises(ValueError):
            make_txn("TXN-EDGE2", "temporary_bank_failure", amount=-500)

    def test_extremely_high_amount_does_not_crash_and_stays_bounded(self) -> None:
        customer = Customer(customer_id="CUST-EDGE3", previous_successes=5, previous_failures=1)
        txn = make_txn("TXN-EDGE3", "expired_payment_method", amount=50_000_000, customer_id="CUST-EDGE3")
        _, _, decision = full_pipeline(txn, customer)
        self.assertGreaterEqual(decision.recovery_probability, 0.0)
        self.assertLessEqual(decision.recovery_probability, 1.0)

    def test_retry_count_already_high_excludes_blind_retry(self) -> None:
        customer = Customer(customer_id="CUST-EDGE4", previous_successes=2, previous_failures=2)
        txn = make_txn("TXN-EDGE4", "temporary_bank_failure", retry_count=10, customer_id="CUST-EDGE4")
        _, _, decision = full_pipeline(txn, customer)
        self.assertNotEqual(decision.recommended_action, RETRY_PAYMENT)

    def test_unknown_diagnosis_handled_safely(self) -> None:
        customer = Customer(customer_id="CUST-EDGE5")
        txn = make_txn("TXN-EDGE5", "never_seen_before_reason", customer_id="CUST-EDGE5")
        _, diagnosis, decision = full_pipeline(txn, customer)
        self.assertIn(decision.recommended_action, decision_engine.ALL_ACTIONS)

    def test_missing_customer_handled_safely(self) -> None:
        txn = make_txn("TXN-EDGE6", "temporary_bank_failure", customer_id="CUST-GHOST")
        _, _, decision = full_pipeline(txn, customer=None)
        self.assertIn(decision.recommended_action, decision_engine.ALL_ACTIONS)

    def test_missing_risk_assessment_handled_safely(self) -> None:
        customer = Customer(customer_id="CUST-EDGE7", previous_successes=3, previous_failures=1)
        txn = make_txn("TXN-EDGE7", "temporary_bank_failure", customer_id="CUST-EDGE7")
        diagnosis = diagnose(txn, customer)  # no risk_assessment passed through
        decision = decide(txn, diagnosis, customer, risk_assessment=None)
        self.assertIn(decision.recommended_action, decision_engine.ALL_ACTIONS)

    def test_diagnosis_confidence_at_zero_escalates(self) -> None:
        customer = Customer(customer_id="CUST-EDGE8", previous_successes=3, previous_failures=1)
        txn = make_txn("TXN-EDGE8", "temporary_bank_failure", customer_id="CUST-EDGE8")
        from recoverx.diagnosis.engine import DiagnosisResult as DR
        forced_diagnosis = DR(
            transaction_id=txn.transaction_id,
            root_cause="TEMPORARY_PAYMENT_FAILURE",
            confidence=0.0,
            evidence=["forced for edge-case test"],
        )
        decision = decide(txn, forced_diagnosis, customer)
        self.assertEqual(decision.recommended_action, ESCALATE_TO_HUMAN)

    def test_diagnosis_confidence_at_one_does_not_force_escalation(self) -> None:
        customer = Customer(customer_id="CUST-EDGE9", previous_successes=8, previous_failures=1)
        txn = make_txn("TXN-EDGE9", "temporary_bank_failure", customer_id="CUST-EDGE9")
        from recoverx.diagnosis.engine import DiagnosisResult as DR
        forced_diagnosis = DR(
            transaction_id=txn.transaction_id,
            root_cause="TEMPORARY_PAYMENT_FAILURE",
            confidence=1.0,
            evidence=["forced for edge-case test"],
        )
        decision = decide(txn, forced_diagnosis, customer)
        self.assertNotEqual(decision.recommended_action, ESCALATE_TO_HUMAN)

    def test_probability_boundary_values_stay_within_bounds(self) -> None:
        customer = Customer(customer_id="CUST-EDGE10", previous_successes=0, previous_failures=100)
        txn = make_txn("TXN-EDGE10", "temporary_bank_failure", retry_count=100, customer_id="CUST-EDGE10")
        _, _, decision = full_pipeline(txn, customer)
        self.assertGreaterEqual(decision.recovery_probability, 0.0)
        self.assertLessEqual(decision.recovery_probability, 1.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
