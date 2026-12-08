"""
Phase 15 tests — "Why did the agent choose this?" explainability. Pure
Python, no framework dependency. Run with:

    python3 -m unittest tests.test_phase15_explainability -v
"""
import unittest

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.risk_engine.engine import assess_risk
from recoverx.diagnosis.engine import diagnose
from recoverx.decision.engine import decide
from recoverx.policy.engine import evaluate_policy
from recoverx.guardrails.engine import evaluate_guardrails
from recoverx.explainability.engine import explain


def _explain_for(transaction, customer=None):
    risk = assess_risk(transaction, customer)
    diagnosis = diagnose(transaction, customer, risk)
    decision = decide(transaction, diagnosis, customer, risk)
    policy = evaluate_policy(transaction, decision, customer, diagnosis, risk)
    guardrail = evaluate_guardrails(transaction, diagnosis, decision, policy, customer)
    return diagnosis, decision, guardrail, explain(diagnosis, decision, guardrail)


class TestPhase15ExplainabilityReasonsTraceable(unittest.TestCase):
    def test_reasons_are_nonempty_for_a_normal_recovery(self) -> None:
        customer = Customer(customer_id="C1", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-1", customer_id="C1", amount=4999, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        diagnosis, decision, guardrail, explanation = _explain_for(txn, customer)
        self.assertFalse(explanation.stopped)
        self.assertGreater(len(explanation.reasons), 0)
        for reason in explanation.reasons:
            self.assertTrue(reason.startswith("✓ "))

    def test_reasons_correspond_to_actual_guardrail_check_messages(self) -> None:
        customer = Customer(customer_id="C2", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-2", customer_id="C2", amount=4999, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        diagnosis, decision, guardrail, explanation = _explain_for(txn, customer)
        passed_messages = {c.message for c in guardrail.checks if c.passed}
        for reason in explanation.reasons:
            stripped = reason[2:]  # remove "✓ " / "✗ " prefix
            self.assertTrue(
                stripped in passed_messages or stripped == diagnosis.explanation or stripped == decision.reason
            )

    def test_stopped_case_returns_failed_checks_as_reasons(self) -> None:
        customer = Customer(customer_id="C3", previous_successes=5, previous_failures=1, opted_out=True)
        txn = Transaction(
            transaction_id="TXN-3", customer_id="C3", amount=1500, payment_method="upi",
            status="failed", failure_reason="expired_payment_method",
        )
        diagnosis, decision, guardrail, explanation = _explain_for(txn, customer)
        self.assertTrue(explanation.stopped)
        self.assertGreater(len(explanation.reasons), 0)
        for reason in explanation.reasons:
            self.assertTrue(reason.startswith("✗ "))
        self.assertEqual(explanation.stop_reason, "CUSTOMER_OPTED_OUT")

    def test_headline_names_the_actual_final_action(self) -> None:
        customer = Customer(customer_id="C4", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-4", customer_id="C4", amount=4999, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        diagnosis, decision, guardrail, explanation = _explain_for(txn, customer)
        readable = guardrail.final_action.replace("_", " ").title()
        self.assertEqual(explanation.headline, f"Why {readable}?")

    def test_stopped_headline_is_generic_why_stopped(self) -> None:
        customer = Customer(customer_id="C5", opted_out=True)
        txn = Transaction(
            transaction_id="TXN-5", customer_id="C5", amount=800, payment_method="card",
            status="failed", failure_reason="customer_abandoned",
        )
        diagnosis, decision, guardrail, explanation = _explain_for(txn, customer)
        self.assertEqual(explanation.headline, "Why was this stopped?")


class TestPhase15ExplainabilitySelectedActionAmongCandidates(unittest.TestCase):
    def test_selected_action_marked_true_in_alternatives(self) -> None:
        customer = Customer(customer_id="C6", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-6", customer_id="C6", amount=4999, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        diagnosis, decision, guardrail, explanation = _explain_for(txn, customer)
        selected = [a for a in explanation.alternatives if a.selected]
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0].action, guardrail.final_action)

    def test_alternatives_include_every_decision_candidate(self) -> None:
        customer = Customer(customer_id="C7", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-7", customer_id="C7", amount=4999, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        diagnosis, decision, guardrail, explanation = _explain_for(txn, customer)
        alt_action_names = {a.action for a in explanation.alternatives}
        self.assertIn(decision.recommended_action, alt_action_names)
        for alt in decision.alternatives:
            self.assertIn(alt.action, alt_action_names)

    def test_alternatives_ranked_by_descending_score_where_scored(self) -> None:
        customer = Customer(customer_id="C8", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-8", customer_id="C8", amount=4999, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        diagnosis, decision, guardrail, explanation = _explain_for(txn, customer)
        scored = [a.score for a in explanation.alternatives if a.note is None]
        self.assertEqual(scored, sorted(scored, reverse=True))

    def test_guardrail_override_action_still_appears_and_is_selected(self) -> None:
        """When guardrails override the AI's recommendation to something not
        in the ranked candidate list (e.g. DO_NOT_CONTACT for an opted-out
        customer whose diagnosis/decision layer never ranked it), the
        explanation must still surface it as the selected action, clearly
        annotated, never silently dropped."""
        customer = Customer(customer_id="C9", opted_out=True)
        txn = Transaction(
            transaction_id="TXN-9", customer_id="C9", amount=700, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        diagnosis, decision, guardrail, explanation = _explain_for(txn, customer)
        selected = [a for a in explanation.alternatives if a.selected]
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0].action, guardrail.final_action)


class TestPhase15ExplainabilityNoFabrication(unittest.TestCase):
    def test_no_fabricated_evidence_across_many_synthetic_cases(self) -> None:
        from recoverx.dataset.generator import generate_synthetic_dataset

        cases = generate_synthetic_dataset(n=150, seed=42)
        for case in cases:
            diagnosis, decision, guardrail, explanation = _explain_for(case.transaction, case.customer)
            allowed_texts = {c.message for c in guardrail.checks} | {diagnosis.explanation, decision.reason}
            for reason in explanation.reasons:
                self.assertIn(reason[2:], allowed_texts)

    def test_does_not_duplicate_guardrail_or_decision_logic(self) -> None:
        import ast
        import inspect
        from recoverx.explainability import engine as explainability_engine

        source = inspect.getsource(explainability_engine)
        for banned in ("CANDIDATE_ACTIONS_BY_ROOT_CAUSE", "MAX_AUTOMATED_RETRIES", "evaluate_policy("):
            self.assertNotIn(banned, source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
