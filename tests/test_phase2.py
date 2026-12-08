"""
Phase 2 tests. Run with:

    python3 -m unittest tests.test_phase2 -v
"""
import unittest

from recoverx.models import Customer, Transaction
from recoverx.risk_engine import assess_risk


class TestPhase2RiskEngine(unittest.TestCase):
    def test_01_temporary_failure_with_strong_history_has_meaningful_risk(self) -> None:
        customer = Customer(customer_id="CUST-T1", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-T1",
            customer_id="CUST-T1",
            amount=4999,
            payment_method="card",
            status="failed",
            failure_reason="temporary_bank_failure",
            retry_count=0,
        )
        result = assess_risk(txn, customer)
        self.assertGreater(result.risk_score, 0)
        self.assertEqual(result.revenue_at_risk, 4999.0)
        self.test1_score = result.risk_score  # stashed for the comparison test below

    def test_02_low_value_weak_case_scores_lower_than_test_1(self) -> None:
        customer_strong = Customer(customer_id="CUST-T2A", previous_successes=8, previous_failures=1)
        txn_strong = Transaction(
            transaction_id="TXN-T2A",
            customer_id="CUST-T2A",
            amount=4999,
            payment_method="card",
            status="failed",
            failure_reason="temporary_bank_failure",
            retry_count=0,
        )
        strong_result = assess_risk(txn_strong, customer_strong)

        customer_weak = Customer(customer_id="CUST-T2B", previous_successes=0, previous_failures=1)
        txn_weak = Transaction(
            transaction_id="TXN-T2B",
            customer_id="CUST-T2B",
            amount=199,
            payment_method="wallet",
            status="failed",
            failure_reason="invalid_payment_details",
            retry_count=0,
        )
        weak_result = assess_risk(txn_weak, customer_weak)

        self.assertLess(weak_result.risk_score, strong_result.risk_score)

    def test_03_repeated_failures_increase_risk(self) -> None:
        customer = Customer(customer_id="CUST-T3", previous_successes=1, previous_failures=5)

        txn_no_retry = Transaction(
            transaction_id="TXN-T3A",
            customer_id="CUST-T3",
            amount=3000,
            payment_method="card",
            status="failed",
            failure_reason="temporary_bank_failure",
            retry_count=0,
        )
        txn_repeated = Transaction(
            transaction_id="TXN-T3B",
            customer_id="CUST-T3",
            amount=3000,
            payment_method="card",
            status="failed",
            failure_reason="temporary_bank_failure",
            retry_count=3,
        )

        result_no_retry = assess_risk(txn_no_retry, customer)
        result_repeated = assess_risk(txn_repeated, customer)

        self.assertGreater(result_repeated.risk_score, result_no_retry.risk_score)

    def test_04_high_value_transaction_reflects_financial_impact(self) -> None:
        customer = Customer(customer_id="CUST-T4", previous_successes=5, previous_failures=1)

        txn_modest = Transaction(
            transaction_id="TXN-T4A",
            customer_id="CUST-T4",
            amount=2000,
            payment_method="card",
            status="failed",
            failure_reason="insufficient_funds",
            retry_count=0,
        )
        txn_high_value = Transaction(
            transaction_id="TXN-T4B",
            customer_id="CUST-T4",
            amount=75000,
            payment_method="card",
            status="failed",
            failure_reason="insufficient_funds",
            retry_count=0,
        )

        result_modest = assess_risk(txn_modest, customer)
        result_high_value = assess_risk(txn_high_value, customer)

        self.assertGreater(result_high_value.risk_score, result_modest.risk_score)
        self.assertEqual(result_high_value.revenue_at_risk, 75000.0)

    def test_05_already_successful_transaction_has_zero_risk(self) -> None:
        customer = Customer(customer_id="CUST-T5", previous_successes=3, previous_failures=0)
        txn = Transaction(
            transaction_id="TXN-T5",
            customer_id="CUST-T5",
            amount=5000,
            payment_method="card",
            status="success",
        )
        result = assess_risk(txn, customer)
        self.assertEqual(result.risk_score, 0)
        self.assertEqual(result.revenue_at_risk, 0.0)

    def test_06_opted_out_customer_is_excluded_from_recovery(self) -> None:
        customer = Customer(customer_id="CUST-T6", opted_out=True)
        txn = Transaction(
            transaction_id="TXN-T6",
            customer_id="CUST-T6",
            amount=9999,
            payment_method="card",
            status="failed",
            failure_reason="temporary_bank_failure",
        )
        result = assess_risk(txn, customer)
        self.assertEqual(result.revenue_at_risk, 0.0)
        self.assertEqual(result.risk_score, 0)
        self.assertTrue(any("opted out" in reason.lower() for reason in result.reasons))

    def test_07_risk_calculation_is_deterministic(self) -> None:
        customer = Customer(customer_id="CUST-T7", previous_successes=4, previous_failures=2)
        txn = Transaction(
            transaction_id="TXN-T7",
            customer_id="CUST-T7",
            amount=6500,
            payment_method="upi",
            status="failed",
            failure_reason="expired_payment_method",
            retry_count=1,
        )
        result_a = assess_risk(txn, customer)
        result_b = assess_risk(txn, customer)
        self.assertEqual(result_a.risk_score, result_b.risk_score)
        self.assertEqual(result_a.risk_level, result_b.risk_level)
        self.assertEqual(result_a.revenue_at_risk, result_b.revenue_at_risk)
        self.assertEqual(result_a.reasons, result_b.reasons)

    def test_08_different_amounts_affect_risk_appropriately(self) -> None:
        customer = Customer(customer_id="CUST-T8", previous_successes=4, previous_failures=1)

        def make_txn(txn_id: str, amount: float) -> Transaction:
            return Transaction(
                transaction_id=txn_id,
                customer_id="CUST-T8",
                amount=amount,
                payment_method="card",
                status="failed",
                failure_reason="insufficient_funds",
                retry_count=0,
            )

        low = assess_risk(make_txn("TXN-T8A", 500), customer)
        medium = assess_risk(make_txn("TXN-T8B", 20000), customer)
        high = assess_risk(make_txn("TXN-T8C", 60000), customer)

        self.assertLess(low.risk_score, medium.risk_score)
        self.assertLess(medium.risk_score, high.risk_score)

    def test_09_invalid_transaction_data_is_rejected_before_scoring(self) -> None:
        # Invalid data must never reach the risk engine in the first place —
        # the Transaction model itself rejects it at construction time.
        with self.assertRaises(ValueError):
            Transaction(
                transaction_id="TXN-T9",
                customer_id="CUST-T9",
                amount=-100,
                payment_method="card",
                status="failed",
                failure_reason="temporary_bank_failure",
            )

    def test_10_risk_score_is_always_between_0_and_100(self) -> None:
        customer_extreme_bad = Customer(customer_id="CUST-T10A", previous_successes=0, previous_failures=20)
        txn_extreme = Transaction(
            transaction_id="TXN-T10A",
            customer_id="CUST-T10A",
            amount=10_000_000,
            payment_method="wallet",
            status="failed",
            failure_reason="totally_unrecognized_reason",
            retry_count=999,
        )
        result_extreme = assess_risk(txn_extreme, customer_extreme_bad)
        self.assertGreaterEqual(result_extreme.risk_score, 0)
        self.assertLessEqual(result_extreme.risk_score, 100)

        customer_extreme_good = Customer(customer_id="CUST-T10B", previous_successes=50, previous_failures=0)
        txn_minimal = Transaction(
            transaction_id="TXN-T10B",
            customer_id="CUST-T10B",
            amount=1,
            payment_method="card",
            status="failed",
            failure_reason="temporary_bank_failure",
            retry_count=0,
        )
        result_minimal = assess_risk(txn_minimal, customer_extreme_good)
        self.assertGreaterEqual(result_minimal.risk_score, 0)
        self.assertLessEqual(result_minimal.risk_score, 100)

    def test_11_comparison_three_transactions_produce_different_non_uniform_results(self) -> None:
        customer = Customer(customer_id="CUST-T11", previous_successes=4, previous_failures=1)

        txn_a = Transaction(
            transaction_id="TXN-T11A",
            customer_id="CUST-T11",
            amount=500,
            payment_method="card",
            status="failed",
            failure_reason="invalid_payment_details",
            retry_count=0,
        )
        txn_b = Transaction(
            transaction_id="TXN-T11B",
            customer_id="CUST-T11",
            amount=15000,
            payment_method="netbanking",
            status="failed",
            failure_reason="expired_payment_method",
            retry_count=1,
        )
        txn_c = Transaction(
            transaction_id="TXN-T11C",
            customer_id="CUST-T11",
            amount=80000,
            payment_method="wallet",
            status="failed",
            failure_reason="customer_abandoned",
            retry_count=2,
        )

        result_a = assess_risk(txn_a, customer)
        result_b = assess_risk(txn_b, customer)
        result_c = assess_risk(txn_c, customer)

        scores = {result_a.risk_score, result_b.risk_score, result_c.risk_score}
        self.assertEqual(len(scores), 3, "all three transactions should score differently")

        levels = {result_a.risk_level, result_b.risk_level, result_c.risk_level}
        self.assertGreater(len(levels), 1, "not every transaction should land in the same risk level")

    def test_12_edge_case_extremely_large_amount_does_not_crash_or_exceed_bounds(self) -> None:
        customer = Customer(customer_id="CUST-T12", previous_successes=2, previous_failures=2)
        txn = Transaction(
            transaction_id="TXN-T12",
            customer_id="CUST-T12",
            amount=999_999_999,
            payment_method="card",
            status="failed",
            failure_reason="unknown",
            retry_count=5,
        )
        result = assess_risk(txn, customer)
        self.assertLessEqual(result.risk_score, 100)

    def test_13_edge_case_zero_and_negative_amount_rejected_at_the_model_layer(self) -> None:
        with self.assertRaises(ValueError):
            Transaction(
                transaction_id="TXN-T13A",
                customer_id="CUST-T13",
                amount=0,
                payment_method="card",
                status="failed",
                failure_reason="temporary_bank_failure",
            )
        with self.assertRaises(ValueError):
            Transaction(
                transaction_id="TXN-T13B",
                customer_id="CUST-T13",
                amount=-50,
                payment_method="card",
                status="failed",
                failure_reason="temporary_bank_failure",
            )

    def test_14_edge_case_unknown_failure_reason_is_handled_not_invented(self) -> None:
        customer = Customer(customer_id="CUST-T14", previous_successes=3, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-T14",
            customer_id="CUST-T14",
            amount=3000,
            payment_method="card",
            status="failed",
            failure_reason="some_brand_new_reason_the_engine_has_never_seen",
            retry_count=0,
        )
        result = assess_risk(txn, customer)
        self.assertTrue(
            any("unrecognized" in reason.lower() for reason in result.reasons),
            "engine should say the reason is unrecognized, not fabricate an explanation for it",
        )

    def test_15_edge_case_maximum_retry_count_is_capped_not_unbounded(self) -> None:
        customer = Customer(customer_id="CUST-T15", previous_successes=2, previous_failures=1)
        txn_capped = Transaction(
            transaction_id="TXN-T15A",
            customer_id="CUST-T15",
            amount=3000,
            payment_method="card",
            status="failed",
            failure_reason="temporary_bank_failure",
            retry_count=3,
        )
        txn_way_over = Transaction(
            transaction_id="TXN-T15B",
            customer_id="CUST-T15",
            amount=3000,
            payment_method="card",
            status="failed",
            failure_reason="temporary_bank_failure",
            retry_count=50,
        )
        result_capped = assess_risk(txn_capped, customer)
        result_way_over = assess_risk(txn_way_over, customer)
        # both hit the same retry weight ceiling, so scores should be equal, not unbounded
        self.assertEqual(result_capped.risk_score, result_way_over.risk_score)

    def test_16_edge_case_missing_customer_degrades_gracefully(self) -> None:
        txn = Transaction(
            transaction_id="TXN-T16",
            customer_id="CUST-UNKNOWN",
            amount=3000,
            payment_method="card",
            status="failed",
            failure_reason="temporary_bank_failure",
            retry_count=0,
        )
        result = assess_risk(txn, customer=None)  # no customer object available
        self.assertGreaterEqual(result.risk_score, 0)
        self.assertLessEqual(result.risk_score, 100)
        self.assertTrue(any("no customer history" in reason.lower() for reason in result.reasons))


if __name__ == "__main__":
    unittest.main(verbosity=2)
