"""
Phase 15 API tests — AI Agent endpoints only.
REQUIRES fastapi + pydantic + httpx. Run with:

    pip install -r requirements.txt
    python3 -m unittest tests.test_phase15_api -v

Skips cleanly if unavailable, same pattern as tests/test_phase7_api.py.
"""
import unittest

try:
    from fastapi.testclient import TestClient
    from recoverx.api.app import app
    FASTAPI_AVAILABLE = True
except ImportError:
    FASTAPI_AVAILABLE = False


def _payload(transaction_id: str, customer_id: str, **overrides):
    txn = {
        "transaction_id": transaction_id, "customer_id": customer_id, "amount": 4999,
        "payment_method": "card", "status": "failed", "failure_reason": "temporary_bank_failure",
        "retry_count": 0,
    }
    txn.update(overrides.pop("transaction", {}))
    customer = {
        "customer_id": customer_id, "past_success_count": 8, "past_failure_count": 1, "opted_out": False,
    }
    customer.update(overrides.pop("customer", {}))
    return {"customer": customer, "transaction": txn}


@unittest.skipUnless(FASTAPI_AVAILABLE, "fastapi/pydantic not installed in this environment")
class TestPhase15AgentAnalyzeAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_analyze_returns_200_with_full_shape(self) -> None:
        resp = self.client.post("/api/v1/agent/analyze", json=_payload("TXN-API-1", "CUST-API-1"))
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        for key in ("risk", "diagnosis", "agent", "decision", "policy", "guardrails", "simulation", "explanation", "audit_timeline"):
            self.assertIn(key, body)

    def test_agent_recommended_action_matches_decision(self) -> None:
        resp = self.client.post("/api/v1/agent/analyze", json=_payload("TXN-API-2", "CUST-API-2"))
        body = resp.json()
        self.assertEqual(body["agent"]["recommended_action"], body["decision"]["recommended_action"])

    def test_invalid_transaction_returns_422(self) -> None:
        payload = _payload("TXN-API-3", "CUST-API-3", transaction={"amount": -5})
        resp = self.client.post("/api/v1/agent/analyze", json=payload)
        self.assertEqual(resp.status_code, 422)

    def test_get_result_after_analyze(self) -> None:
        self.client.post("/api/v1/agent/analyze", json=_payload("TXN-API-4", "CUST-API-4"))
        resp = self.client.get("/api/v1/agent/TXN-API-4")
        self.assertEqual(resp.status_code, 200)

    def test_get_unknown_transaction_returns_404(self) -> None:
        resp = self.client.get("/api/v1/agent/NONEXISTENT-TXN")
        self.assertEqual(resp.status_code, 404)

    def test_explain_endpoint_after_analyze(self) -> None:
        self.client.post("/api/v1/agent/analyze", json=_payload("TXN-API-5", "CUST-API-5"))
        resp = self.client.get("/api/v1/agent/TXN-API-5/explain")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertIn("headline", body)
        self.assertIn("reasons", body)
        self.assertIn("alternatives", body)

    def test_audit_timeline_endpoint_after_analyze(self) -> None:
        self.client.post("/api/v1/agent/analyze", json=_payload("TXN-API-6", "CUST-API-6"))
        resp = self.client.get("/api/v1/agent/TXN-API-6/audit-timeline")
        self.assertEqual(resp.status_code, 200)
        events = resp.json()
        self.assertGreater(len(events), 0)
        self.assertIn("event_type", events[0])

    def test_opt_out_scenario_stops_via_api(self) -> None:
        resp = self.client.post(
            "/api/v1/agent/analyze",
            json=_payload("TXN-API-7", "CUST-API-7", customer={"opted_out": True}),
        )
        body = resp.json()
        self.assertTrue(body["guardrails"]["stopped"])
        self.assertEqual(body["guardrails"]["stop_reason"], "CUSTOMER_OPTED_OUT")

    def test_existing_recovery_endpoint_unaffected(self) -> None:
        """Backward compatibility: the Phase 7 endpoint must behave exactly
        as before, with Phase 15 installed alongside it."""
        resp = self.client.post("/api/v1/recovery/analyze", json=_payload("TXN-API-8", "CUST-API-8"))
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertNotIn("agent", body)
        self.assertNotIn("guardrails", body)


@unittest.skipUnless(FASTAPI_AVAILABLE, "fastapi/pydantic not installed in this environment")
class TestPhase15PolicyConfigAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_policy_config_endpoint(self) -> None:
        resp = self.client.get("/api/v1/agent/policy/config")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        for key in (
            "max_retries", "min_recovery_probability", "min_expected_recovery_value",
            "allowed_actions", "customer_opt_out_protection", "automatic_action_enabled",
        ):
            self.assertIn(key, body)

    def test_policy_config_route_registered_before_dynamic_transaction_route(self) -> None:
        """Regression guard for the exact route-collision bug documented and
        fixed in Phase 10 (recoverx/api/routes/recovery.py) — this proves
        /agent/policy/config does not get swallowed by /agent/{transaction_id}."""
        resp = self.client.get("/api/v1/agent/policy/config")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("max_retries", resp.json())


@unittest.skipUnless(FASTAPI_AVAILABLE, "fastapi/pydantic not installed in this environment")
class TestPhase15AgentEvaluationReportAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_default_report(self) -> None:
        resp = self.client.get("/api/v1/agent/evaluation/report?n=300")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["total_cases"], 300)

    def test_same_seed_is_deterministic_across_requests(self) -> None:
        resp_a = self.client.get("/api/v1/agent/evaluation/report?n=300&seed=99")
        resp_b = self.client.get("/api/v1/agent/evaluation/report?n=300&seed=99")
        self.assertEqual(resp_a.json(), resp_b.json())

    def test_zero_or_negative_n_rejected(self) -> None:
        resp = self.client.get("/api/v1/agent/evaluation/report?n=0")
        self.assertGreaterEqual(resp.status_code, 400)
        self.assertLess(resp.status_code, 500)

    def test_excessive_n_rejected(self) -> None:
        resp = self.client.get("/api/v1/agent/evaluation/report?n=999999999")
        self.assertGreaterEqual(resp.status_code, 400)
        self.assertLess(resp.status_code, 500)

    def test_evaluation_route_registered_before_dynamic_transaction_route(self) -> None:
        resp = self.client.get("/api/v1/agent/evaluation/report?n=50")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["total_cases"], 50)


@unittest.skipUnless(FASTAPI_AVAILABLE, "fastapi/pydantic not installed in this environment")
class TestPhase15NoSecretsOrUnsafeCalls(unittest.TestCase):
    def test_no_hardcoded_secrets_in_agent_routes(self) -> None:
        import inspect
        from recoverx.api.routes import agent as agent_routes

        source = inspect.getsource(agent_routes)
        for banned in ("sk-", "api_key=\"", "API_KEY=\"", "eval(", "exec(", "pickle.", "shell=True", "os.system"):
            self.assertNotIn(banned, source)

    def test_cors_still_narrow_with_agent_router_installed(self) -> None:
        from recoverx.api.app import app as fastapi_app

        cors_middleware = [m for m in fastapi_app.user_middleware if "CORS" in m.cls.__name__]
        self.assertEqual(len(cors_middleware), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
