"""
Phase 13 tests. Pure Python, no framework dependency. Run with:

    python3 -m unittest tests.test_phase13 -v
"""
import ast
import inspect
import unittest

from recoverx.dataset import generate_synthetic_dataset, SyntheticCase
from recoverx.dataset import generator as dataset_generator
from recoverx.evaluation import evaluate, run_baseline_retry, EvaluationReport
from recoverx.evaluation import engine as evaluation_engine
from recoverx.risk_engine import assess_risk
from recoverx.diagnosis import diagnose
from recoverx.decision.engine import RETRY_PAYMENT


class TestPhase13DatasetGenerator(unittest.TestCase):
    def test_generates_requested_count(self) -> None:
        cases = generate_synthetic_dataset(n=100, seed=1)
        self.assertEqual(len(cases), 100)

    def test_deterministic_same_seed_produces_identical_dataset(self) -> None:
        cases_a = generate_synthetic_dataset(n=200, seed=7)
        cases_b = generate_synthetic_dataset(n=200, seed=7)
        for a, b in zip(cases_a, cases_b):
            self.assertEqual(a.transaction.transaction_id, b.transaction.transaction_id)
            self.assertEqual(a.transaction.amount, b.transaction.amount)
            self.assertEqual(a.transaction.failure_reason, b.transaction.failure_reason)
            self.assertEqual(a.customer.previous_successes, b.customer.previous_successes)

    def test_different_seeds_produce_different_datasets(self) -> None:
        cases_a = generate_synthetic_dataset(n=100, seed=1)
        cases_b = generate_synthetic_dataset(n=100, seed=2)
        amounts_a = [c.transaction.amount for c in cases_a]
        amounts_b = [c.transaction.amount for c in cases_b]
        self.assertNotEqual(amounts_a, amounts_b)

    def test_every_case_is_a_valid_transaction_and_customer(self) -> None:
        cases = generate_synthetic_dataset(n=300, seed=42)
        for case in cases:
            self.assertGreater(case.transaction.amount, 0)
            self.assertEqual(case.transaction.customer_id, case.customer.customer_id)
            self.assertIn(case.transaction.status, {"success", "failed"})

    def test_produces_mix_of_statuses(self) -> None:
        cases = generate_synthetic_dataset(n=1000, seed=42)
        statuses = {c.transaction.status for c in cases}
        self.assertEqual(statuses, {"success", "failed"})

    def test_produces_mix_of_customer_profiles(self) -> None:
        cases = generate_synthetic_dataset(n=1000, seed=42)
        profiles = {c.profile for c in cases}
        self.assertEqual(profiles, {"loyal", "new", "problem"})

    def test_produces_mix_of_failure_reasons(self) -> None:
        cases = generate_synthetic_dataset(n=1000, seed=42)
        reasons = {c.transaction.failure_reason for c in cases if c.transaction.status == "failed"}
        self.assertGreater(len(reasons), 3)

    def test_opted_out_is_a_minority(self) -> None:
        cases = generate_synthetic_dataset(n=2000, seed=42)
        opted_out_count = sum(1 for c in cases if c.customer.opted_out)
        self.assertLess(opted_out_count / len(cases), 0.15)
        self.assertGreater(opted_out_count, 0)

    def test_invalid_n_rejected(self) -> None:
        with self.assertRaises(ValueError):
            generate_synthetic_dataset(n=0)
        with self.assertRaises(ValueError):
            generate_synthetic_dataset(n=-5)

    def test_generator_does_not_access_database_or_network(self) -> None:
        tree = ast.parse(inspect.getsource(dataset_generator))
        imported_modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_modules.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module)
        self.assertNotIn("sqlite3", imported_modules)
        self.assertFalse(any(m.startswith("recoverx.database") for m in imported_modules))
        source = inspect.getsource(dataset_generator)
        self.assertNotIn("requests.", source)

    def test_generator_never_uses_global_random_module_directly(self) -> None:
        # mechanical proof of determinism: every random call must go through
        # the seeded `rng` parameter, never the bare `random.` module-level
        # functions (which would depend on unseeded global state).
        source = inspect.getsource(dataset_generator)
        # allow "random.Random(" (constructing the seeded instance itself)
        # but no other bare random.<func>( calls
        for line in source.splitlines():
            if "random.Random(" in line:
                continue
            self.assertNotRegex(line, r"(?<!rng)\brandom\.(random|randint|choice|choices|uniform)\(")


class TestPhase13Evaluation(unittest.TestCase):
    def test_baseline_recovers_zero_for_already_successful_transaction(self) -> None:
        from recoverx.models import Customer, Transaction
        customer = Customer(customer_id="C1")
        txn = Transaction(transaction_id="TXN-1", customer_id="C1", amount=1000, payment_method="card", status="success")
        risk = assess_risk(txn, customer)
        diagnosis = diagnose(txn, customer, risk)
        result = run_baseline_retry(txn, customer, diagnosis)
        self.assertEqual(result.simulated_recovery_amount, 0.0)

    def test_baseline_recovers_zero_when_retry_not_a_coherent_option(self) -> None:
        from recoverx.models import Customer, Transaction
        customer = Customer(customer_id="C2")
        txn = Transaction(
            transaction_id="TXN-2", customer_id="C2", amount=2000, payment_method="unknown",
            status="failed", failure_reason="customer_abandoned",
        )
        risk = assess_risk(txn, customer)
        diagnosis = diagnose(txn, customer, risk)
        result = run_baseline_retry(txn, customer, diagnosis)
        self.assertEqual(result.simulated_recovery_amount, 0.0)

    def test_baseline_attempts_retry_for_a_normal_failed_payment(self) -> None:
        from recoverx.models import Customer, Transaction
        customer = Customer(customer_id="C3", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-3", customer_id="C3", amount=3000, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure", retry_count=0,
        )
        risk = assess_risk(txn, customer)
        diagnosis = diagnose(txn, customer, risk)
        result = run_baseline_retry(txn, customer, diagnosis)
        self.assertEqual(result.action, RETRY_PAYMENT)

    def test_evaluate_empty_dataset_produces_zeroed_report(self) -> None:
        report = evaluate([])
        self.assertEqual(report.total_cases, 0)
        self.assertEqual(report.total_revenue_at_risk, 0.0)
        self.assertIsNone(report.improvement_fraction)

    def test_evaluate_counts_every_case(self) -> None:
        cases = generate_synthetic_dataset(n=50, seed=42)
        report = evaluate([(c.transaction, c.customer) for c in cases])
        self.assertEqual(report.total_cases, 50)

    def test_evaluate_policy_breakdown_sums_to_total(self) -> None:
        cases = generate_synthetic_dataset(n=100, seed=42)
        report = evaluate([(c.transaction, c.customer) for c in cases])
        bucket_count_sum = sum(b.count for b in report.recoverx_by_policy_decision.values())
        self.assertEqual(bucket_count_sum, report.total_cases)

    def test_escalated_and_blocked_cases_show_zero_recovery(self) -> None:
        # Documents the honest, structural finding from real execution: only
        # RETRY_PAYMENT/WAIT_AND_RETRY simulate nonzero recovery (Phase 6),
        # so ESCALATE/BLOCK buckets always show simulated_recovery == 0 --
        # this is expected, not a bug, and this test guards against it
        # silently changing (which WOULD indicate a real bug: escalated
        # cases should never appear to have "recovered" money).
        cases = generate_synthetic_dataset(n=300, seed=42)
        report = evaluate([(c.transaction, c.customer) for c in cases])
        for key in ("ESCALATE", "BLOCK"):
            if key in report.recoverx_by_policy_decision:
                self.assertEqual(report.recoverx_by_policy_decision[key].simulated_recovery, 0.0)

    def test_deterministic_same_dataset_twice(self) -> None:
        cases = generate_synthetic_dataset(n=100, seed=42)
        pairs = [(c.transaction, c.customer) for c in cases]
        report_a = evaluate(pairs)
        report_b = evaluate(pairs)
        self.assertEqual(report_a.recoverx_net_recovered, report_b.recoverx_net_recovered)
        self.assertEqual(report_a.baseline_net_recovered, report_b.baseline_net_recovered)

    def test_evaluation_does_not_mutate_input_cases(self) -> None:
        import copy
        cases = generate_synthetic_dataset(n=20, seed=42)
        pairs = [(c.transaction, c.customer) for c in cases]
        pairs_before = copy.deepcopy(pairs)
        evaluate(pairs)
        for (txn, cust), (txn_before, cust_before) in zip(pairs, pairs_before):
            self.assertEqual(txn, txn_before)
            self.assertEqual(cust, cust_before)

    def test_evaluation_does_not_access_database(self) -> None:
        tree = ast.parse(inspect.getsource(evaluation_engine))
        imported_modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_modules.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module)
        self.assertNotIn("sqlite3", imported_modules)
        self.assertFalse(any(m.startswith("recoverx.database") for m in imported_modules))

    def test_baseline_never_claims_real_recovery(self) -> None:
        from recoverx.models import Customer, Transaction
        customer = Customer(customer_id="C4", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-4", customer_id="C4", amount=3000, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure", retry_count=0,
        )
        risk = assess_risk(txn, customer)
        diagnosis = diagnose(txn, customer, risk)
        result = run_baseline_retry(txn, customer, diagnosis)
        self.assertIn("SIMULATED", result.message)


if __name__ == "__main__":
    unittest.main(verbosity=2)
