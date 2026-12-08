"""
Phase 15 tests — Batch Revenue Recovery Evaluation (AI Agent pipeline). Pure
Python, no framework dependency. Run with:

    python3 -m unittest tests.test_phase15_evaluation -v
"""
import unittest

from recoverx.dataset.generator import generate_synthetic_dataset
from recoverx.evaluation.agent_evaluation import evaluate_agent, AgentEvaluationReport
from recoverx.guardrails.models import MerchantRecoveryPolicy


class TestPhase15EvaluationCorrectness(unittest.TestCase):
    def test_empty_dataset_produces_zeroed_report(self) -> None:
        report = evaluate_agent([])
        self.assertEqual(report.total_cases, 0)
        self.assertEqual(report.total_revenue_at_risk, 0.0)
        self.assertIsNone(report.recovery_rate)
        self.assertEqual(report.revenue_recovery_percentage, 0.0)
        self.assertEqual(report.average_recovery_value, 0.0)

    def test_total_cases_matches_input_count(self) -> None:
        cases = generate_synthetic_dataset(n=250, seed=42)
        report = evaluate_agent([(c.transaction, c.customer) for c in cases])
        self.assertEqual(report.total_cases, 250)

    def test_eligible_cases_never_exceeds_total_cases(self) -> None:
        cases = generate_synthetic_dataset(n=250, seed=42)
        report = evaluate_agent([(c.transaction, c.customer) for c in cases])
        self.assertLessEqual(report.eligible_cases, report.total_cases)

    def test_successful_recoveries_never_exceeds_recovery_attempts(self) -> None:
        cases = generate_synthetic_dataset(n=250, seed=42)
        report = evaluate_agent([(c.transaction, c.customer) for c in cases])
        self.assertLessEqual(report.successful_recoveries, report.recovery_attempts)

    def test_recovery_rate_is_successful_over_attempts(self) -> None:
        cases = generate_synthetic_dataset(n=250, seed=42)
        report = evaluate_agent([(c.transaction, c.customer) for c in cases])
        if report.recovery_attempts > 0:
            expected = round(report.successful_recoveries / report.recovery_attempts, 4)
            self.assertEqual(report.recovery_rate, expected)

    def test_revenue_recovery_percentage_is_recovered_over_at_risk(self) -> None:
        cases = generate_synthetic_dataset(n=250, seed=42)
        report = evaluate_agent([(c.transaction, c.customer) for c in cases])
        if report.total_revenue_at_risk > 0:
            expected = round(report.revenue_recovered / report.total_revenue_at_risk, 4)
            self.assertEqual(report.revenue_recovery_percentage, expected)

    def test_average_recovery_value_is_recovered_over_successful_recoveries(self) -> None:
        cases = generate_synthetic_dataset(n=250, seed=42)
        report = evaluate_agent([(c.transaction, c.customer) for c in cases])
        if report.successful_recoveries > 0:
            expected = round(report.revenue_recovered / report.successful_recoveries, 2)
            self.assertEqual(report.average_recovery_value, expected)

    def test_customer_opt_outs_match_actual_opted_out_customers(self) -> None:
        cases = generate_synthetic_dataset(n=250, seed=42)
        report = evaluate_agent([(c.transaction, c.customer) for c in cases])
        expected = sum(1 for c in cases if c.customer.opted_out)
        self.assertEqual(report.customer_opt_outs, expected)

    def test_all_counts_are_non_negative(self) -> None:
        cases = generate_synthetic_dataset(n=250, seed=42)
        report = evaluate_agent([(c.transaction, c.customer) for c in cases])
        for field in (
            "total_cases", "eligible_cases", "recovery_attempts", "successful_recoveries",
            "blocked_actions", "customer_opt_outs", "stopped_cases",
        ):
            self.assertGreaterEqual(getattr(report, field), 0)


class TestPhase15EvaluationDeterminism(unittest.TestCase):
    def test_same_seed_produces_identical_report(self) -> None:
        cases = generate_synthetic_dataset(n=200, seed=42)
        pairs = [(c.transaction, c.customer) for c in cases]
        report_a = evaluate_agent(pairs)
        report_b = evaluate_agent(pairs)
        self.assertEqual(report_a, report_b)

    def test_evaluation_does_not_mutate_input_cases(self) -> None:
        import copy

        cases = generate_synthetic_dataset(n=50, seed=42)
        pairs = [(c.transaction, c.customer) for c in cases]
        pairs_before = copy.deepcopy(pairs)
        evaluate_agent(pairs)
        for (txn, cust), (txn_before, cust_before) in zip(pairs, pairs_before):
            self.assertEqual(txn, txn_before)
            self.assertEqual(cust, cust_before)

    def test_dataset_generator_itself_remains_deterministic_with_a_seed(self) -> None:
        cases_a = generate_synthetic_dataset(n=100, seed=99)
        cases_b = generate_synthetic_dataset(n=100, seed=99)
        for a, b in zip(cases_a, cases_b):
            self.assertEqual(a.transaction.transaction_id, b.transaction.transaction_id)
            self.assertEqual(a.transaction.amount, b.transaction.amount)

    def test_results_reproducible_across_repeated_full_runs(self) -> None:
        report_a = evaluate_agent(
            [(c.transaction, c.customer) for c in generate_synthetic_dataset(n=500, seed=7)]
        )
        report_b = evaluate_agent(
            [(c.transaction, c.customer) for c in generate_synthetic_dataset(n=500, seed=7)]
        )
        self.assertEqual(report_a, report_b)


class TestPhase15EvaluationNoInventedGroundTruth(unittest.TestCase):
    def test_report_has_no_precision_recall_f1_or_auc_fields(self) -> None:
        """This project's synthetic dataset generator deliberately does not
        fabricate a ground-truth 'should have recovered' label (Phase 13) —
        so this report must not expose classification metrics that would
        require inventing one."""
        report = AgentEvaluationReport()
        for banned_field in ("precision", "recall", "f1", "f1_score", "roc_auc", "auc"):
            self.assertFalse(hasattr(report, banned_field))

    def test_at_the_standard_5000_case_scale_runs_successfully(self) -> None:
        cases = generate_synthetic_dataset(n=5000)
        report = evaluate_agent([(c.transaction, c.customer) for c in cases])
        self.assertEqual(report.total_cases, 5000)
        self.assertGreater(report.total_revenue_at_risk, 0)


class TestPhase15EvaluationMerchantPolicyIsRespected(unittest.TestCase):
    def test_disabling_automation_increases_stopped_cases(self) -> None:
        cases = generate_synthetic_dataset(n=300, seed=42)
        pairs = [(c.transaction, c.customer) for c in cases]
        default_report = evaluate_agent(pairs)
        no_auto_report = evaluate_agent(pairs, MerchantRecoveryPolicy(automatic_action_enabled=False))
        self.assertGreaterEqual(no_auto_report.stopped_cases, default_report.stopped_cases)


if __name__ == "__main__":
    unittest.main(verbosity=2)
