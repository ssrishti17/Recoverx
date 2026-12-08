"""
Phase 8 API tests — checkout-abandonment endpoint only.
REQUIRES fastapi + pydantic + httpx. Run with:

    pip install -r requirements.txt
    python3 -m unittest tests.test_phase8_api -v

Skips cleanly (not fails) if those packages aren't installed, same pattern as
tests/test_phase7_api.py.
"""
import unittest
from datetime import datetime, timedelta, timezone

try:
    from fastapi.testclient import TestClient
    from recoverx.api.app import app
    FASTAPI_AVAILABLE = True
except ImportError:
    FASTAPI_AVAILABLE = False

NOW = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)


@unittest.skipUnless(FASTAPI_AVAILABLE, "fastapi/pydantic not installed in this environment")
class TestPhase8CheckoutAbandonmentAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def _payload(self, started_minutes_ago=90, last_activity_minutes_ago=60, **overrides):
        payload = {
            "customer": {
                "customer_id": "CUST-CA-001",
                "past_success_count": 6,
                "past_failure_count": 1,
                "opted_out": False,
            },
            "checkout": {
                "checkout_id": "CHK-API-001",
                "customer_id": "CUST-CA-001",
                "amount": 2999,
                "currency": "INR",
                "checkout_started_at": (NOW - timedelta(minutes=started_minutes_ago)).isoformat(),
                "last_activity_at": (NOW - timedelta(minutes=last_activity_minutes_ago)).isoformat(),
                "payment_attempted": False,
                "payment_status": None,
                "previous_recovery_attempts": 0,
            },
            "reference_time": NOW.isoformat(),
        }
        payload.update(overrides)
        return payload

    def test_normal_abandoned_checkout(self) -> None:
        resp = self.client.post("/api/v1/recovery/checkout-abandonment/analyze", json=self._payload())
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["abandonment"]["is_abandoned"])
        self.assertIsNotNone(body["decision"])
        self.assertIn("SIMULATED", body["simulation"]["message"])

    def test_high_value_abandoned_checkout_escalates(self) -> None:
        payload = self._payload()
        payload["checkout"]["amount"] = 75000
        payload["checkout"]["checkout_id"] = "CHK-API-HV"
        resp = self.client.post("/api/v1/recovery/checkout-abandonment/analyze", json=payload)
        body = resp.json()
        self.assertEqual(body["policy"]["decision"], "ESCALATE")

    def test_opted_out_customer_do_not_contact(self) -> None:
        payload = self._payload()
        payload["customer"]["opted_out"] = True
        payload["checkout"]["checkout_id"] = "CHK-API-OPTOUT"
        resp = self.client.post("/api/v1/recovery/checkout-abandonment/analyze", json=payload)
        body = resp.json()
        self.assertEqual(body["policy"]["final_action"], "DO_NOT_CONTACT")

    def test_recently_completed_checkout_no_pipeline(self) -> None:
        payload = self._payload(started_minutes_ago=10, last_activity_minutes_ago=1)
        payload["checkout"]["payment_attempted"] = True
        payload["checkout"]["payment_status"] = "success"
        payload["checkout"]["checkout_id"] = "CHK-API-DONE"
        resp = self.client.post("/api/v1/recovery/checkout-abandonment/analyze", json=payload)
        body = resp.json()
        self.assertFalse(body["abandonment"]["is_abandoned"])
        self.assertIsNone(body["decision"])

    def test_repeated_recovery_attempts_blocked(self) -> None:
        payload = self._payload()
        payload["checkout"]["previous_recovery_attempts"] = 2
        payload["checkout"]["checkout_id"] = "CHK-API-REPEAT"
        resp = self.client.post("/api/v1/recovery/checkout-abandonment/analyze", json=payload)
        body = resp.json()
        self.assertIn("MAX_CONTACT_ATTEMPTS", body["policy"]["blocked_rules"])

    def test_invalid_amount_rejected(self) -> None:
        payload = self._payload()
        payload["checkout"]["amount"] = -100
        resp = self.client.post("/api/v1/recovery/checkout-abandonment/analyze", json=payload)
        self.assertGreaterEqual(resp.status_code, 400)
        self.assertLess(resp.status_code, 500)

    def test_customer_checkout_id_mismatch_rejected(self) -> None:
        payload = self._payload()
        payload["checkout"]["customer_id"] = "SOMEONE-ELSE"
        resp = self.client.post("/api/v1/recovery/checkout-abandonment/analyze", json=payload)
        self.assertGreaterEqual(resp.status_code, 400)
        self.assertLess(resp.status_code, 500)

    def test_existing_recovery_analyze_endpoint_unaffected(self) -> None:
        # Preserve Phase 7 behavior -- the original endpoint must still work
        # after this phase's changes.
        payload = {
            "customer": {"customer_id": "CUST-P7", "past_success_count": 8, "past_failure_count": 1, "opted_out": False},
            "transaction": {
                "transaction_id": "TXN-P7-CHECK", "customer_id": "CUST-P7", "amount": 4999,
                "status": "failed", "failure_reason": "temporary_bank_failure",
                "retry_count": 0, "payment_method": "card",
            },
        }
        resp = self.client.post("/api/v1/recovery/analyze", json=payload)
        self.assertEqual(resp.status_code, 200)

    def test_no_business_logic_duplicated_in_route(self) -> None:
        import inspect
        from recoverx.api.routes import recovery as recovery_routes
        source = inspect.getsource(recovery_routes.analyze_checkout_abandonment)
        for token in ["risk_score =", "MAX_AUTOMATED_RETRIES", "HIGH_VALUE_THRESHOLD", "ABANDONMENT_THRESHOLD_MINUTES ="]:
            self.assertNotIn(token, source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
