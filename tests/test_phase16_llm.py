"""Real LLM provider: narrative-only, validated, always falls back safely."""
import json
import os
import unittest
from unittest import mock

import httpx

from recoverx.agent.engine import run_agent
from recoverx.agent.provider import get_default_provider
from recoverx.agent.llm_provider import OpenAIReasoningProvider, validate_narrative, SYSTEM_PROMPT
from recoverx.decision.engine import decide
from recoverx.diagnosis.engine import diagnose
from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.risk_engine.engine import assess_risk


def _case():
    txn = Transaction(
        transaction_id="TXN-L1", customer_id="C1", amount=1800, payment_method="card",
        status="failed", failure_reason="expired_payment_method",
    )
    customer = Customer(customer_id="C1", previous_successes=3, previous_failures=1)
    risk = assess_risk(txn, customer)
    diagnosis = diagnose(txn, customer, risk)
    decision = decide(txn, diagnosis, customer, risk)
    return txn, customer, risk, diagnosis, decision


def _provider(handler):
    return OpenAIReasoningProvider(api_key="test-key", transport=httpx.MockTransport(handler))


def _ok(text):
    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})
    return handler


GOOD = (
    "The card on file has expired, so retrying it would fail again. Sending a payment link lets the "
    "customer pay with a working method, which is why that is the recommended step."
)


class TestOpenAIProvider(unittest.TestCase):
    def test_valid_llm_text_is_used_and_provider_is_named_openai(self):
        txn, customer, risk, diagnosis, decision = _case()
        provider = _provider(_ok(GOOD))
        result = run_agent(txn, diagnosis, decision, customer, risk, provider=provider)
        self.assertEqual(result.reasoning, GOOD)
        self.assertEqual(result.provider, "openai")

    def test_llm_never_changes_diagnosis_confidence_or_action(self):
        txn, customer, risk, diagnosis, decision = _case()
        baseline = run_agent(txn, diagnosis, decision, customer, risk)
        llm = run_agent(txn, diagnosis, decision, customer, risk, provider=_provider(_ok(GOOD)))
        self.assertEqual(llm.diagnosis, baseline.diagnosis)
        self.assertEqual(llm.confidence, baseline.confidence)
        self.assertEqual(llm.recommended_action, baseline.recommended_action)
        self.assertEqual(llm.evidence, baseline.evidence)

    def test_http_error_falls_back_to_deterministic(self):
        txn, customer, risk, diagnosis, decision = _case()
        provider = _provider(lambda request: httpx.Response(500, json={"error": "boom"}))
        result = run_agent(txn, diagnosis, decision, customer, risk, provider=provider)
        self.assertEqual(result.provider, "deterministic-fallback")
        self.assertIn(diagnosis.root_cause, result.reasoning)
        self.assertIn("llm call failed", provider.last_error)

    def test_network_error_falls_back(self):
        def handler(request):
            raise httpx.ConnectError("no network")
        txn, customer, risk, diagnosis, decision = _case()
        result = run_agent(txn, diagnosis, decision, customer, risk, provider=_provider(handler))
        self.assertEqual(result.provider, "deterministic-fallback")

    def test_malformed_json_falls_back(self):
        txn, customer, risk, diagnosis, decision = _case()
        provider = _provider(lambda request: httpx.Response(200, json={"unexpected": True}))
        result = run_agent(txn, diagnosis, decision, customer, risk, provider=provider)
        self.assertEqual(result.provider, "deterministic-fallback")

    def test_output_recommending_a_different_action_is_rejected(self):
        txn, customer, risk, diagnosis, decision = _case()
        # make sure the sneaky action is genuinely not among the recommendation + alternatives
        allowed = {decision.recommended_action} | {a.action for a in decision.alternatives}
        banned = [a for a in ("NO_ACTION", "DO_NOT_CONTACT", "OFFER_LIMITED_INCENTIVE", "SEND_REMINDER") if a not in allowed]
        self.assertTrue(banned, "test needs at least one action outside the scored set")
        sneaky = f"The assistant believes {banned[0]} would work better here, despite the engine's choice of a link."
        result = run_agent(txn, diagnosis, decision, customer, risk, provider=_provider(_ok(sneaky)))
        self.assertEqual(result.provider, "deterministic-fallback")
        self.assertEqual(result.recommended_action, decision.recommended_action)

    def test_empty_and_overlong_outputs_are_rejected(self):
        _, _, _, _, decision = _case()
        self.assertIsNone(validate_narrative("", decision))
        self.assertIsNone(validate_narrative("too short", decision))
        self.assertIsNone(validate_narrative("x" * 5000, decision))
        self.assertEqual(validate_narrative("  " + GOOD + "\n", decision), GOOD)

    def test_request_sends_facts_and_guardrail_prompt_with_bearer_key(self):
        seen = {}

        def handler(request):
            seen["auth"] = request.headers["authorization"]
            seen["url"] = str(request.url)
            seen["body"] = json.loads(request.content)
            return httpx.Response(200, json={"choices": [{"message": {"content": GOOD}}]})

        txn, customer, risk, diagnosis, decision = _case()
        run_agent(txn, diagnosis, decision, customer, risk, provider=_provider(handler))
        self.assertEqual(seen["auth"], "Bearer test-key")
        self.assertTrue(seen["url"].endswith("/chat/completions"))
        user_msg = seen["body"]["messages"][1]["content"]
        self.assertIn(diagnosis.root_cause, user_msg)
        self.assertIn(decision.recommended_action, user_msg)
        self.assertEqual(seen["body"]["messages"][0]["content"], SYSTEM_PROMPT)
        self.assertIn("do not change", SYSTEM_PROMPT.lower())

    def test_empty_api_key_is_refused(self):
        with self.assertRaises(ValueError):
            OpenAIReasoningProvider(api_key="")


class TestProviderSelection(unittest.TestCase):
    def test_default_is_deterministic(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(get_default_provider().name, "deterministic")

    def test_openai_only_when_flag_and_key_are_both_set(self):
        with mock.patch.dict(os.environ, {"RECOVERX_LLM_PROVIDER": "openai", "RECOVERX_LLM_API_KEY": "k"}, clear=True):
            self.assertIsInstance(get_default_provider(), OpenAIReasoningProvider)
        with mock.patch.dict(os.environ, {"RECOVERX_LLM_API_KEY": "k"}, clear=True):
            self.assertEqual(get_default_provider().name, "deterministic")


if __name__ == "__main__":
    unittest.main()
