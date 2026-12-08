"""
Phase 7 API tests. REQUIRES fastapi + pydantic + httpx to be installed.

⚠️ These tests could NOT be executed in the sandbox this project was built in
— there is no network access to install fastapi/pydantic there (confirmed:
`pip install fastapi` fails with "No matching distribution found", and
`ModuleNotFoundError` for fastapi/pydantic/starlette). They are UNVERIFIED —
REQUIRES LOCAL EXECUTION. Run them yourself with:

    pip install -r requirements.txt
    python3 -m unittest tests.test_phase7_api -v

If anything fails, the fix is almost certainly in recoverx/api/routes/recovery.py
or recoverx/api/schemas/recovery.py, not in the (already-verified) engines
those files call.
"""
import unittest

try:
    from fastapi.testclient import TestClient
    from recoverx.api.app import app
    FASTAPI_AVAILABLE = True
except ImportError:
    FASTAPI_AVAILABLE = False


@unittest.skipUnless(FASTAPI_AVAILABLE, "fastapi/pydantic not installed in this environment")
class TestPhase7API(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def _valid_payload(self, **overrides):
        payload = {
            "customer": {
                "customer_id": "CUST-001",
                "past_payment_count": 9,
                "past_success_count": 8,
                "past_failure_count": 1,
                "opted_out": False,
            },
            "transaction": {
                "transaction_id": "TXN-001",
                "customer_id": "CUST-001",
                "amount": 4999,
                "currency": "INR",
                "status": "failed",
                "failure_reason": "temporary_bank_failure",
                "retry_count": 0,
                "payment_method": "card",
            },
        }
        payload.update(overrides)
        return payload

    def test_01_health_endpoint(self) -> None:
        resp = self.client.get("/api/v1/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "healthy")

    def test_02_valid_recovery_request(self) -> None:
        resp = self.client.post("/api/v1/recovery/analyze", json=self._valid_payload())
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        for key in ("risk", "diagnosis", "decision", "policy", "simulation"):
            self.assertIn(key, body)

    def test_03_invalid_amount_rejected(self) -> None:
        payload = self._valid_payload()
        payload["transaction"]["amount"] = -500
        resp = self.client.post("/api/v1/recovery/analyze", json=payload)
        self.assertGreaterEqual(resp.status_code, 400)
        self.assertLess(resp.status_code, 500)

    def test_04_invalid_payment_method_rejected(self) -> None:
        payload = self._valid_payload()
        payload["transaction"]["payment_method"] = "cryptocurrency"
        resp = self.client.post("/api/v1/recovery/analyze", json=payload)
        self.assertGreaterEqual(resp.status_code, 400)
        self.assertLess(resp.status_code, 500)

    def test_05_missing_required_field_rejected(self) -> None:
        payload = self._valid_payload()
        del payload["transaction"]["amount"]
        resp = self.client.post("/api/v1/recovery/analyze", json=payload)
        self.assertGreaterEqual(resp.status_code, 400)
        self.assertLess(resp.status_code, 500)

    def test_06_customer_transaction_id_mismatch_rejected(self) -> None:
        payload = self._valid_payload()
        payload["transaction"]["customer_id"] = "SOMEONE-ELSE"
        resp = self.client.post("/api/v1/recovery/analyze", json=payload)
        self.assertGreaterEqual(resp.status_code, 400)
        self.assertLess(resp.status_code, 500)

    def test_07_opted_out_customer_preserved(self) -> None:
        payload = self._valid_payload()
        payload["customer"]["opted_out"] = True
        resp = self.client.post("/api/v1/recovery/analyze", json=payload)
        body = resp.json()
        self.assertEqual(body["policy"]["final_action"], "DO_NOT_CONTACT")

    def test_08_high_value_transaction_escalates(self) -> None:
        payload = self._valid_payload()
        payload["transaction"]["amount"] = 80000
        payload["transaction"]["transaction_id"] = "TXN-HV"
        resp = self.client.post("/api/v1/recovery/analyze", json=payload)
        body = resp.json()
        self.assertEqual(body["policy"]["decision"], "ESCALATE")

    def test_09_retry_limit_respected(self) -> None:
        payload = self._valid_payload()
        payload["transaction"]["retry_count"] = 5
        payload["transaction"]["transaction_id"] = "TXN-RETRY"
        resp = self.client.post("/api/v1/recovery/analyze", json=payload)
        body = resp.json()
        self.assertNotEqual(body["simulation"]["action"], "RETRY_PAYMENT")

    def test_10_successful_transaction_terminal(self) -> None:
        payload = self._valid_payload()
        payload["transaction"]["status"] = "success"
        payload["transaction"]["failure_reason"] = None
        payload["transaction"]["transaction_id"] = "TXN-SUCCESS"
        resp = self.client.post("/api/v1/recovery/analyze", json=payload)
        body = resp.json()
        self.assertEqual(body["policy"]["final_action"], "NO_ACTION")

    def test_11_unknown_failure_reason(self) -> None:
        payload = self._valid_payload()
        payload["transaction"]["failure_reason"] = "never_seen_reason"
        payload["transaction"]["transaction_id"] = "TXN-UNKNOWN"
        resp = self.client.post("/api/v1/recovery/analyze", json=payload)
        body = resp.json()
        self.assertEqual(body["diagnosis"]["root_cause"], "UNKNOWN")

    def test_12_simulator_uses_policy_decision(self) -> None:
        payload = self._valid_payload()
        payload["transaction"]["amount"] = 80000
        payload["transaction"]["transaction_id"] = "TXN-POLICY-AUTH"
        resp = self.client.post("/api/v1/recovery/analyze", json=payload)
        body = resp.json()
        self.assertEqual(body["simulation"]["action"], body["policy"]["final_action"])

    def test_13_policy_modified_action_reaches_simulator(self) -> None:
        payload = self._valid_payload()
        payload["transaction"]["failure_reason"] = "customer_abandoned"
        payload["transaction"]["amount"] = 2000
        payload["transaction"]["transaction_id"] = "TXN-MODIFY"
        resp = self.client.post("/api/v1/recovery/analyze", json=payload)
        body = resp.json()
        self.assertEqual(body["simulation"]["action"], body["policy"]["final_action"])

    def test_14_blocked_action_not_executed(self) -> None:
        payload = self._valid_payload()
        payload["transaction"]["retry_count"] = 3
        payload["transaction"]["transaction_id"] = "TXN-BLOCKED"
        resp = self.client.post("/api/v1/recovery/analyze", json=payload)
        body = resp.json()
        self.assertNotEqual(body["simulation"]["action"], "RETRY_PAYMENT")

    def test_15_simulation_explicitly_labeled(self) -> None:
        resp = self.client.post("/api/v1/recovery/analyze", json=self._valid_payload())
        body = resp.json()
        self.assertIn("SIMULATED", body["simulation"]["message"])

    def test_16_same_request_twice_deterministic(self) -> None:
        payload = self._valid_payload()
        resp_a = self.client.post("/api/v1/recovery/analyze", json=payload)
        resp_b = self.client.post("/api/v1/recovery/analyze", json=payload)
        self.assertEqual(resp_a.json()["decision"]["recommended_action"], resp_b.json()["decision"]["recommended_action"])
        self.assertEqual(resp_a.json()["simulation"]["simulation_id"], resp_b.json()["simulation"]["simulation_id"])

    def test_17_no_network_calls_in_route_source(self) -> None:
        import inspect
        from recoverx.api.routes import recovery as recovery_routes
        source = inspect.getsource(recovery_routes)
        for token in ["requests.", "urllib.request", "socket.", "smtplib"]:
            self.assertNotIn(token, source)

    def test_18_no_payment_provider_access(self) -> None:
        import inspect
        from recoverx.api import app as app_module
        source = inspect.getsource(app_module)
        for token in ["razorpay", "stripe", "paypal"]:
            self.assertNotIn(token, source.lower())

    def test_19_no_duplicated_engine_logic_in_routes(self) -> None:
        import inspect
        from recoverx.api.routes import recovery as recovery_routes
        source = inspect.getsource(recovery_routes)
        # the routes module should never define its own risk/decision constants
        for token in ["risk_score =", "MAX_AUTOMATED_RETRIES", "HIGH_VALUE_THRESHOLD"]:
            self.assertNotIn(token, source)

    def test_20_health_endpoint_no_database_dependency(self) -> None:
        # health check must not import sqlite3 anywhere in the app module
        import inspect
        from recoverx.api import app as app_module
        source = inspect.getsource(app_module)
        self.assertNotIn("sqlite3", source)
        resp = self.client.get("/api/v1/health")
        self.assertEqual(resp.status_code, 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
