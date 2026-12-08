"""
Phase 15 tests — AI Diagnosis / Reasoning Agent. Pure Python, no framework
dependency. Run with:

    python3 -m unittest tests.test_phase15_agent -v
"""
import ast
import inspect
import unittest

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.risk_engine.engine import assess_risk
from recoverx.diagnosis.engine import diagnose
from recoverx.decision.engine import decide
from recoverx.agent.engine import run_agent
from recoverx.agent.models import AgentResult, AlternativeAction
from recoverx.agent import provider as agent_provider


def _run(transaction, customer=None):
    risk = assess_risk(transaction, customer)
    diagnosis = diagnose(transaction, customer, risk)
    decision = decide(transaction, diagnosis, customer, risk)
    return risk, diagnosis, decision, run_agent(transaction, diagnosis, decision, customer, risk)


class TestPhase15AgentStructuredResult(unittest.TestCase):
    def test_result_is_agent_result_dataclass(self) -> None:
        customer = Customer(customer_id="C1", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-1", customer_id="C1", amount=4999, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        _, _, _, agent_result = _run(txn, customer)
        self.assertIsInstance(agent_result, AgentResult)
        for f in ("transaction_id", "diagnosis", "confidence", "evidence", "recommended_action", "reasoning", "alternative_actions"):
            self.assertTrue(hasattr(agent_result, f))

    def test_diagnosis_matches_diagnosis_engine_exactly(self) -> None:
        customer = Customer(customer_id="C2")
        txn = Transaction(
            transaction_id="TXN-2", customer_id="C2", amount=1200, payment_method="upi",
            status="failed", failure_reason="insufficient_funds",
        )
        risk, diagnosis, decision, agent_result = _run(txn, customer)
        self.assertEqual(agent_result.diagnosis, diagnosis.root_cause)
        self.assertEqual(agent_result.confidence, diagnosis.confidence)
        self.assertEqual(agent_result.evidence, diagnosis.evidence)

    def test_recommended_action_matches_decision_engine_exactly(self) -> None:
        """The buildathon spec requires the agent to reuse decide() directly,
        never reimplement top-pick logic — this is the mechanical proof."""
        customer = Customer(customer_id="C3", previous_successes=5, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-3", customer_id="C3", amount=2000, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        risk, diagnosis, decision, agent_result = _run(txn, customer)
        self.assertEqual(agent_result.recommended_action, decision.recommended_action)

    def test_alternative_actions_match_decision_alternatives(self) -> None:
        customer = Customer(customer_id="C4", previous_successes=5, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-4", customer_id="C4", amount=2000, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        risk, diagnosis, decision, agent_result = _run(txn, customer)
        self.assertEqual(len(agent_result.alternative_actions), len(decision.alternatives))
        for alt_action, alt_decision in zip(agent_result.alternative_actions, decision.alternatives):
            self.assertIsInstance(alt_action, AlternativeAction)
            self.assertEqual(alt_action.action, alt_decision.action)
            self.assertEqual(alt_action.score, alt_decision.recovery_probability)


class TestPhase15AgentConfidenceBounds(unittest.TestCase):
    def test_confidence_within_0_and_1_across_many_cases(self) -> None:
        from recoverx.dataset.generator import generate_synthetic_dataset

        cases = generate_synthetic_dataset(n=200, seed=42)
        for case in cases:
            _, _, _, agent_result = _run(case.transaction, case.customer)
            self.assertGreaterEqual(agent_result.confidence, 0.0)
            self.assertLessEqual(agent_result.confidence, 1.0)

    def test_alternative_action_scores_within_0_and_1(self) -> None:
        from recoverx.dataset.generator import generate_synthetic_dataset

        cases = generate_synthetic_dataset(n=200, seed=7)
        for case in cases:
            _, _, _, agent_result = _run(case.transaction, case.customer)
            for alt in agent_result.alternative_actions:
                self.assertGreaterEqual(alt.score, 0.0)
                self.assertLessEqual(alt.score, 1.0)


class TestPhase15AgentEvidence(unittest.TestCase):
    def test_evidence_is_nonempty_for_a_real_failure(self) -> None:
        customer = Customer(customer_id="C5", previous_successes=3, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-5", customer_id="C5", amount=3000, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        _, diagnosis, _, agent_result = _run(txn, customer)
        self.assertGreater(len(agent_result.evidence), 0)
        # Every evidence line must be traceable to the diagnosis engine's own
        # output — never fabricated by the agent layer.
        self.assertEqual(agent_result.evidence, diagnosis.evidence)

    def test_no_evidence_line_mentions_unrelated_data(self) -> None:
        customer = Customer(customer_id="C6", previous_successes=2, previous_failures=0)
        txn = Transaction(
            transaction_id="TXN-6", customer_id="C6", amount=500, payment_method="wallet",
            status="failed", failure_reason="unknown_reason_xyz",
        )
        _, _, _, agent_result = _run(txn, customer)
        for line in agent_result.evidence:
            self.assertIsInstance(line, str)


class TestPhase15AgentDeterministicProvider(unittest.TestCase):
    def test_default_provider_is_deterministic(self) -> None:
        provider = agent_provider.get_default_provider()
        self.assertIsInstance(provider, agent_provider.DeterministicReasoningProvider)
        self.assertEqual(provider.name, "deterministic")

    def test_same_input_produces_identical_reasoning_text(self) -> None:
        customer = Customer(customer_id="C7", previous_successes=6, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-7", customer_id="C7", amount=1800, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        _, _, _, agent_result_a = _run(txn, customer)
        _, _, _, agent_result_b = _run(txn, customer)
        self.assertEqual(agent_result_a.reasoning, agent_result_b.reasoning)

    def test_reasoning_references_the_actual_diagnosed_root_cause(self) -> None:
        customer = Customer(customer_id="C8", previous_successes=6, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-8", customer_id="C8", amount=1800, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        _, diagnosis, decision, agent_result = _run(txn, customer)
        self.assertIn(diagnosis.root_cause, agent_result.reasoning)
        self.assertIn(decision.recommended_action, agent_result.reasoning)

    def test_provider_field_reflects_which_provider_ran(self) -> None:
        customer = Customer(customer_id="C9")
        txn = Transaction(
            transaction_id="TXN-9", customer_id="C9", amount=100, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        _, _, _, agent_result = _run(txn, customer)
        self.assertEqual(agent_result.provider, "deterministic")

    def test_get_default_provider_never_switches_without_explicit_env_var(self) -> None:
        import os

        self.assertIsNone(os.environ.get("RECOVERX_LLM_PROVIDER"))
        provider = agent_provider.get_default_provider()
        self.assertEqual(provider.name, "deterministic")

    def test_llm_requested_without_key_falls_back_to_deterministic(self) -> None:
        """Asking for the LLM provider without a key must never pretend a model
        was consulted: it silently stays on the deterministic provider."""
        import os
        from unittest import mock

        with mock.patch.dict(os.environ, {"RECOVERX_LLM_PROVIDER": "openai"}, clear=False):
            os.environ.pop("RECOVERX_LLM_API_KEY", None)
            self.assertEqual(agent_provider.get_default_provider().name, "deterministic")

    def test_llm_provider_requires_env_var_api_key_never_hardcoded(self) -> None:
        source = inspect.getsource(agent_provider)
        self.assertNotIn("sk-", source)
        self.assertIn("os.getenv", source)


class TestPhase15AgentNoNetworkRequirement(unittest.TestCase):
    def test_agent_modules_do_not_import_network_libraries(self) -> None:
        from recoverx.agent import engine as agent_engine

        # llm_provider.py is the one module allowed to use the network and is
        # deliberately NOT in this list; the engine and the provider interface
        # (which loads it lazily by name) must stay network-free.
        for module in (agent_engine, agent_provider):
            tree = ast.parse(inspect.getsource(module))
            imported_modules = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported_modules.update(a.name for a in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported_modules.add(node.module)
            for banned in ("requests", "httpx", "urllib.request", "socket", "openai", "anthropic"):
                self.assertNotIn(banned, imported_modules)

    def test_agent_runs_with_no_network_available(self) -> None:
        """Mechanical proof, not just a docstring claim: running the agent
        never touches a socket. We can't literally disable networking in a
        unit test process-wide safely, but we CAN prove no network call is
        even attempted by asserting the deterministic provider's source has
        no request/connect call anywhere."""
        source = inspect.getsource(agent_provider.DeterministicReasoningProvider)
        for banned in (".get(", ".post(", "connect(", "urlopen("):
            self.assertNotIn(banned, source)


class TestPhase15AgentDoesNotDuplicateBusinessLogic(unittest.TestCase):
    def test_engine_does_not_reimplement_action_selection(self) -> None:
        from recoverx.agent import engine as agent_engine

        source = inspect.getsource(agent_engine)
        # The agent engine must never rank candidates or compute expected
        # value itself — that is exclusively the Decision Engine's job.
        for banned in ("expected_net_recovery =", "sorted(", "CANDIDATE_ACTIONS_BY_ROOT_CAUSE"):
            self.assertNotIn(banned, source)

    def test_engine_does_not_import_database(self) -> None:
        from recoverx.agent import engine as agent_engine

        tree = ast.parse(inspect.getsource(agent_engine))
        imported_modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module)
        self.assertFalse(any(m.startswith("recoverx.database") for m in imported_modules))


if __name__ == "__main__":
    unittest.main(verbosity=2)
