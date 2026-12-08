"""
Phase 12 API tests — what-if endpoint only.
REQUIRES fastapi + pydantic + httpx. Run with:

    pip install -r requirements.txt
    python3 -m unittest tests.test_phase12_api -v

Skips cleanly if unavailable, same pattern as tests/test_phase7_api.py.
"""
import unittest

try:
    from fastapi.testclient import TestClient
    from recoverx.api.app import app
    FASTAPI_AVAILABLE = True
except ImportError:
    FASTAPI_AVAILABLE = False


@unittest.skipUnless(FASTAPI_AVAILABLE, "fastapi/pydantic not installed in this environment")
class TestPhase12WhatIfAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def _payload(self, **overrides):
        payload = {
            "customer": {"customer_id": "CUST-WI-1", "past_success_count": 8, "past_failure_count": 1, "opted_out": False},
            "transaction": {
                "transaction_id": "TXN-WI-1", "customer_id": "CUST-WI-1", "amount": 4999,
                "status": "failed", "failure_reason": "temporary_bank_failure",
                "retry_count": 0, "payment_method": "card",
            },
        }
        payload.update(overrides)
        return payload

    def test_returns_multiple_strategy_options(self) -> None:
        resp = self.client.post("/api/v1/recovery/what-if", json=self._payload())
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertGreater(len(body["options"]), 1)

    def test_options_include_policy_feasibility(self) -> None:
        resp = self.client.post("/api/v1/recovery/what-if", json=self._payload())
        body = resp.json()
        for option in body["options"]:
            self.assertIn(option["policy_decision"], {"ALLOW", "BLOCK", "MODIFY", "ESCALATE"})

    def test_high_value_transaction_shows_escalation(self) -> None:
        payload = self._payload()
        payload["transaction"]["amount"] = 80000
        payload["transaction"]["transaction_id"] = "TXN-WI-HV"
        resp = self.client.post("/api/v1/recovery/what-if", json=payload)
        body = resp.json()
        retry_option = next(o for o in body["options"] if o["action"] == "RETRY_PAYMENT")
        self.assertEqual(retry_option["policy_decision"], "ESCALATE")

    def test_already_successful_transaction_returns_empty_options(self) -> None:
        payload = self._payload()
        payload["transaction"]["status"] = "success"
        payload["transaction"]["failure_reason"] = None
        payload["transaction"]["transaction_id"] = "TXN-WI-SUCCESS"
        resp = self.client.post("/api/v1/recovery/what-if", json=payload)
        body = resp.json()
        self.assertEqual(body["options"], [])

    def test_invalid_amount_rejected(self) -> None:
        payload = self._payload()
        payload["transaction"]["amount"] = -100
        resp = self.client.post("/api/v1/recovery/what-if", json=payload)
        self.assertGreaterEqual(resp.status_code, 400)
        self.assertLess(resp.status_code, 500)

    def test_what_if_never_calls_the_simulator(self) -> None:
        import inspect
        from recoverx.api.routes import whatif as whatif_routes
        source = inspect.getsource(whatif_routes)
        self.assertNotIn("simulate(", source)

    def test_route_has_no_duplicated_strategy_logic(self) -> None:
        import inspect
        from recoverx.api.routes import whatif as whatif_routes
        source = inspect.getsource(whatif_routes.what_if)
        for token in ["HIGH_VALUE_THRESHOLD", "CANDIDATE_ACTIONS_BY_ROOT_CAUSE", "risk_score ="]:
            self.assertNotIn(token, source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
