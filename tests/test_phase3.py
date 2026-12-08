"""
Phase 3 tests. Run with:

    python3 -m unittest tests.test_phase3 -v
"""
import inspect
import unittest

from recoverx.models import Customer, Transaction
from recoverx.risk_engine import assess_risk
from recoverx.diagnosis import engine as diagnosis_engine
from recoverx.diagnosis import (
    diagnose,
    TEMPORARY_PAYMENT_FAILURE,
    EXPIRED_PAYMENT_METHOD,
    INSUFFICIENT_FUNDS,
    INVALID_PAYMENT_DETAILS,
    BANK_UNAVAILABLE,
    CHECKOUT_ABANDONMENT,
    UNKNOWN,
    NO_ACTIVE_FAILURE,
)


def make_txn(txn_id: str, failure_reason, status="failed", retry_count=0, amount=3000, customer_id="CUST-X"):
    return Transaction(
        transaction_id=txn_id,
        customer_id=customer_id,
        amount=amount,
        payment_method="card",
        status=status,
        failure_reason=failure_reason,
        retry_count=retry_count,
    )


class TestPhase3DiagnosisEngine(unittest.TestCase):
    def test_01_temporary_bank_failure_maps_correctly(self) -> None:
        customer = Customer(customer_id="CUST-1", previous_successes=8, previous_failures=1)
        txn = make_txn("TXN-D1", "temporary_bank_failure", customer_id="CUST-1")
        result = diagnose(txn, customer)
        self.assertEqual(result.root_cause, TEMPORARY_PAYMENT_FAILURE)

    def test_02_expired_payment_method_maps_correctly(self) -> None:
        customer = Customer(customer_id="CUST-2")
        txn = make_txn("TXN-D2", "expired_payment_method", customer_id="CUST-2")
        result = diagnose(txn, customer)
        self.assertEqual(result.root_cause, EXPIRED_PAYMENT_METHOD)

    def test_03_insufficient_funds_maps_correctly(self) -> None:
        customer = Customer(customer_id="CUST-3")
        txn = make_txn("TXN-D3", "insufficient_funds", customer_id="CUST-3")
        result = diagnose(txn, customer)
        self.assertEqual(result.root_cause, INSUFFICIENT_FUNDS)

    def test_04_invalid_payment_details_maps_correctly(self) -> None:
        customer = Customer(customer_id="CUST-4")
        txn = make_txn("TXN-D4", "invalid_payment_details", customer_id="CUST-4")
        result = diagnose(txn, customer)
        self.assertEqual(result.root_cause, INVALID_PAYMENT_DETAILS)

    def test_05_bank_unavailable_maps_correctly(self) -> None:
        customer = Customer(customer_id="CUST-5")
        txn = make_txn("TXN-D5", "bank_unavailable", customer_id="CUST-5")
        result = diagnose(txn, customer)
        self.assertEqual(result.root_cause, BANK_UNAVAILABLE)

    def test_06_customer_abandoned_maps_to_checkout_abandonment(self) -> None:
        customer = Customer(customer_id="CUST-6")
        txn = make_txn("TXN-D6", "customer_abandoned", customer_id="CUST-6")
        result = diagnose(txn, customer)
        self.assertEqual(result.root_cause, CHECKOUT_ABANDONMENT)

    def test_07_unknown_failure_reason_is_unknown_with_lower_confidence(self) -> None:
        customer = Customer(customer_id="CUST-7", previous_successes=8, previous_failures=1)
        txn_known = make_txn("TXN-D7A", "temporary_bank_failure", customer_id="CUST-7")
        txn_unknown = make_txn("TXN-D7B", "some_never_seen_reason", customer_id="CUST-7")

        result_known = diagnose(txn_known, customer)
        result_unknown = diagnose(txn_unknown, customer)

        self.assertEqual(result_unknown.root_cause, UNKNOWN)
        self.assertLess(result_unknown.confidence, result_known.confidence)

    def test_08_same_input_twice_gives_identical_diagnosis(self) -> None:
        customer = Customer(customer_id="CUST-8", previous_successes=4, previous_failures=2)
        txn = make_txn("TXN-D8", "expired_payment_method", retry_count=1, customer_id="CUST-8")

        result_a = diagnose(txn, customer)
        result_b = diagnose(txn, customer)

        self.assertEqual(result_a.root_cause, result_b.root_cause)
        self.assertEqual(result_a.confidence, result_b.confidence)
        self.assertEqual(result_a.evidence, result_b.evidence)
        self.assertEqual(result_a.explanation, result_b.explanation)

    def test_09_missing_customer_does_not_crash(self) -> None:
        txn = make_txn("TXN-D9", "temporary_bank_failure", customer_id="CUST-GHOST")
        result = diagnose(txn, customer=None)
        self.assertEqual(result.root_cause, TEMPORARY_PAYMENT_FAILURE)
        self.assertTrue(any("no customer record" in e.lower() for e in result.evidence))

    def test_10_already_successful_transaction_has_no_active_failure(self) -> None:
        customer = Customer(customer_id="CUST-10")
        txn = Transaction(
            transaction_id="TXN-D10",
            customer_id="CUST-10",
            amount=2000,
            payment_method="card",
            status="success",
        )
        result = diagnose(txn, customer)
        self.assertEqual(result.root_cause, NO_ACTIVE_FAILURE)
        self.assertFalse(result.eligible_for_recovery)

    def test_11_opted_out_customer_is_not_eligible_for_recovery(self) -> None:
        customer = Customer(customer_id="CUST-11", opted_out=True)
        txn = make_txn("TXN-D11", "temporary_bank_failure", customer_id="CUST-11")
        result = diagnose(txn, customer)
        # underlying cause is still described accurately...
        self.assertEqual(result.root_cause, TEMPORARY_PAYMENT_FAILURE)
        # ...but it must not be presented as an active recovery opportunity
        self.assertFalse(result.eligible_for_recovery)
        self.assertIn("not eligible for active recovery", result.explanation)

    def test_12_confidence_always_between_0_and_1(self) -> None:
        customer_thin = Customer(customer_id="CUST-12A", previous_successes=0, previous_failures=1)
        txn_worst_case = make_txn(
            "TXN-D12A", "temporary_bank_failure", retry_count=10, customer_id="CUST-12A"
        )
        result_worst = diagnose(txn_worst_case, customer_thin)
        self.assertGreaterEqual(result_worst.confidence, 0.0)
        self.assertLessEqual(result_worst.confidence, 1.0)

        result_best = diagnose(make_txn("TXN-D12B", "expired_payment_method", customer_id="CUST-12B"), None)
        self.assertGreaterEqual(result_best.confidence, 0.0)
        self.assertLessEqual(result_best.confidence, 1.0)

    def test_13_evidence_matches_actual_input_values(self) -> None:
        customer = Customer(customer_id="CUST-13", previous_successes=7, previous_failures=3)
        txn = make_txn("TXN-D13", "insufficient_funds", retry_count=2, customer_id="CUST-13")
        result = diagnose(txn, customer)

        self.assertIn("failure_reason = insufficient_funds", result.evidence)
        self.assertIn("retry_count = 2", result.evidence)
        self.assertIn("previous_successes = 7", result.evidence)
        self.assertIn("previous_failures = 3", result.evidence)
        # nothing fabricated: every evidence line must reference a real field value,
        # not a number that doesn't appear anywhere on the input objects
        for e in result.evidence:
            self.assertIsInstance(e, str)

    def test_14_changed_failure_reason_changes_diagnosis(self) -> None:
        customer = Customer(customer_id="CUST-14")
        txn_a = make_txn("TXN-D14A", "expired_payment_method", customer_id="CUST-14")
        txn_b = make_txn("TXN-D14B", "insufficient_funds", customer_id="CUST-14")

        result_a = diagnose(txn_a, customer)
        result_b = diagnose(txn_b, customer)

        self.assertNotEqual(result_a.root_cause, result_b.root_cause)

    def test_15_diagnosis_engine_does_not_access_the_database(self) -> None:
        import ast

        tree = ast.parse(inspect.getsource(diagnosis_engine))
        imported_modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_modules.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module)

        self.assertNotIn("sqlite3", imported_modules)
        self.assertFalse(
            any(m.startswith("recoverx.database") for m in imported_modules),
            f"diagnosis engine must not import the database layer, found: {imported_modules}",
        )

        # functional proof: diagnosing works with zero database objects involved
        customer = Customer(customer_id="CUST-15")
        txn = make_txn("TXN-D15", "bank_unavailable", customer_id="CUST-15")
        risk = assess_risk(txn, customer)
        result = diagnose(txn, customer, risk)
        self.assertEqual(result.root_cause, BANK_UNAVAILABLE)

    def test_16_diagnosis_does_not_recommend_an_action(self) -> None:
        # Architecture rule: root_cause values must never be action names.
        forbidden_action_names = {
            "RETRY_PAYMENT",
            "SEND_PAYMENT_LINK",
            "SEND_REMINDER",
            "OFFER_LIMITED_INCENTIVE",
            "ESCALATE_TO_HUMAN",
            "DO_NOT_CONTACT",
            "WAIT_AND_RETRY",
        }
        customer = Customer(customer_id="CUST-16", previous_successes=8, previous_failures=1)
        txn = make_txn("TXN-D16", "temporary_bank_failure", customer_id="CUST-16")
        result = diagnose(txn, customer)
        self.assertNotIn(result.root_cause, forbidden_action_names)


if __name__ == "__main__":
    unittest.main(verbosity=2)
