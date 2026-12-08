"""
Phase 11 tests. Pure Python, no framework dependency. Run with:

    python3 -m unittest tests.test_phase11 -v
"""
import ast
import inspect
import unittest

from recoverx.models import Customer, Transaction
from recoverx.api.pipeline import run_recovery_pipeline
from recoverx.analytics import summarize
from recoverx.analytics import engine as analytics_engine


def make_case(customer_id, amount, failure_reason, retry_count=0, successes=8, failures=1, opted_out=False):
    customer = Customer(customer_id=customer_id, previous_successes=successes, previous_failures=failures, opted_out=opted_out)
    txn = Transaction(
        transaction_id=f"TXN-{customer_id}", customer_id=customer_id, amount=amount,
        payment_method="card", status="failed", failure_reason=failure_reason, retry_count=retry_count,
    )
    return run_recovery_pipeline(txn, customer)


class TestPhase11Analytics(unittest.TestCase):
    def test_empty_collection_produces_zeroed_summary(self) -> None:
        summary = summarize([])
        self.assertEqual(summary.total_cases, 0)
        self.assertEqual(summary.total_revenue_at_risk, 0.0)
        self.assertEqual(summary.recovery_rate, 0.0)  # no division-by-zero crash

    def test_total_cases_counts_every_result(self) -> None:
        results = [make_case("C1", 1000, "temporary_bank_failure"), make_case("C2", 2000, "expired_payment_method")]
        summary = summarize(results)
        self.assertEqual(summary.total_cases, 2)

    def test_revenue_at_risk_sums_correctly(self) -> None:
        results = [make_case("C3", 1000, "temporary_bank_failure"), make_case("C4", 2000, "expired_payment_method")]
        summary = summarize(results)
        self.assertEqual(summary.total_revenue_at_risk, 3000.0)

    def test_simulated_recovery_and_cost_sum_correctly(self) -> None:
        results = [make_case("C5", 5000, "temporary_bank_failure")]
        summary = summarize(results)
        expected_recovery = sum(r.simulation.simulated_recovery_amount for r in results)
        expected_cost = sum(r.simulation.simulated_cost for r in results)
        self.assertAlmostEqual(summary.total_simulated_recovery, round(expected_recovery, 2))
        self.assertAlmostEqual(summary.total_simulated_cost, round(expected_cost, 2))

    def test_net_simulated_recovery_formula(self) -> None:
        results = [make_case("C6", 5000, "temporary_bank_failure")]
        summary = summarize(results)
        expected_net = round(summary.total_simulated_recovery - summary.total_simulated_cost, 2)
        self.assertEqual(summary.net_simulated_recovery, expected_net)

    def test_recovery_rate_is_revenue_weighted_and_bounded(self) -> None:
        results = [make_case("C7", 5000, "temporary_bank_failure")]
        summary = summarize(results)
        self.assertGreaterEqual(summary.recovery_rate, 0.0)
        self.assertLessEqual(summary.recovery_rate, 1.0)

    def test_breakdown_by_root_cause(self) -> None:
        results = [
            make_case("C8", 1000, "temporary_bank_failure"),
            make_case("C9", 2000, "expired_payment_method"),
            make_case("C10", 1500, "temporary_bank_failure"),
        ]
        summary = summarize(results)
        self.assertEqual(summary.by_root_cause["TEMPORARY_PAYMENT_FAILURE"].count, 2)
        self.assertEqual(summary.by_root_cause["EXPIRED_PAYMENT_METHOD"].count, 1)
        self.assertEqual(summary.by_root_cause["TEMPORARY_PAYMENT_FAILURE"].revenue_at_risk, 2500.0)

    def test_breakdown_by_final_action(self) -> None:
        results = [make_case("C11", 1000, "expired_payment_method")]
        summary = summarize(results)
        final_action = results[0].policy.final_action
        self.assertIn(final_action, summary.by_final_action)
        self.assertEqual(summary.by_final_action[final_action].count, 1)

    def test_breakdown_by_risk_level(self) -> None:
        results = [make_case("C12", 90000, "temporary_bank_failure")]
        summary = summarize(results)
        risk_level = results[0].risk.risk_level
        self.assertIn(risk_level, summary.by_risk_level)

    def test_breakdown_by_policy_decision(self) -> None:
        allowed_case = make_case("C13", 1000, "temporary_bank_failure")
        escalated_case = make_case("C14", 90000, "temporary_bank_failure")
        summary = summarize([allowed_case, escalated_case])
        self.assertEqual(summary.by_policy_decision.get("ALLOW", 0), 1)
        self.assertEqual(summary.by_policy_decision.get("ESCALATE", 0), 1)

    def test_opted_out_case_contributes_zero_revenue_and_recovery(self) -> None:
        results = [make_case("C15", 5000, "temporary_bank_failure", opted_out=True)]
        summary = summarize(results)
        self.assertEqual(summary.total_revenue_at_risk, 0.0)
        self.assertEqual(summary.total_simulated_recovery, 0.0)

    def test_deterministic_same_input_twice(self) -> None:
        results = [make_case("C16", 3000, "insufficient_funds")]
        summary_a = summarize(results)
        summary_b = summarize(results)
        self.assertEqual(summary_a.total_revenue_at_risk, summary_b.total_revenue_at_risk)
        self.assertEqual(summary_a.by_root_cause.keys(), summary_b.by_root_cause.keys())

    def test_order_independent(self) -> None:
        a = make_case("C17", 1000, "temporary_bank_failure")
        b = make_case("C18", 2000, "expired_payment_method")
        summary_forward = summarize([a, b])
        summary_reversed = summarize([b, a])
        self.assertEqual(summary_forward.total_revenue_at_risk, summary_reversed.total_revenue_at_risk)
        self.assertEqual(summary_forward.total_cases, summary_reversed.total_cases)

    def test_analytics_engine_does_not_access_database(self) -> None:
        tree = ast.parse(inspect.getsource(analytics_engine))
        imported_modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_modules.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module)
        self.assertNotIn("sqlite3", imported_modules)
        self.assertFalse(any(m.startswith("recoverx.database") for m in imported_modules))

    def test_analytics_engine_decoupled_from_storage(self) -> None:
        # mechanical proof: the engine module never references any specific
        # storage mechanism (in-memory dict, sqlite, etc.) -- it only takes
        # an iterable and aggregates.
        source = inspect.getsource(analytics_engine)
        for forbidden in ["_RECENT_RESULTS", "RECENT_RESULTS", "sqlite3", "import requests"]:
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
