"""
Phase 11 API tests — analytics endpoint only.
REQUIRES fastapi + pydantic + httpx. Run with:

    pip install -r requirements.txt
    python3 -m unittest tests.test_phase11_api -v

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
class TestPhase11AnalyticsAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def _analyze(self, transaction_id: str, customer_id: str, amount: float, failure_reason: str):
        payload = {
            "customer": {"customer_id": customer_id, "past_success_count": 8, "past_failure_count": 1, "opted_out": False},
            "transaction": {
                "transaction_id": transaction_id, "customer_id": customer_id, "amount": amount,
                "status": "failed", "failure_reason": failure_reason,
                "retry_count": 0, "payment_method": "card",
            },
        }
        return self.client.post("/api/v1/recovery/analyze", json=payload)

    def test_summary_reflects_analyzed_cases(self) -> None:
        self._analyze("TXN-AN-1", "CUST-AN-1", 3000, "temporary_bank_failure")
        resp = self.client.get("/api/v1/analytics/summary")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertGreaterEqual(body["total_cases"], 1)
        self.assertGreaterEqual(body["total_revenue_at_risk"], 3000)

    def test_checkout_abandonment_cases_are_included(self) -> None:
        # This is the exact bug found during Phase 11 development: checkout-
        # abandonment cases were never stored, so they were invisible here.
        from datetime import datetime, timedelta, timezone
        now = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
        payload = {
            "customer": {"customer_id": "CUST-AN-CHK", "past_success_count": 5, "past_failure_count": 1, "opted_out": False},
            "checkout": {
                "checkout_id": "CHK-AN-1", "customer_id": "CUST-AN-CHK", "amount": 1500,
                "checkout_started_at": (now - timedelta(minutes=90)).isoformat(),
                "last_activity_at": (now - timedelta(minutes=60)).isoformat(),
                "payment_attempted": False, "payment_status": None, "previous_recovery_attempts": 0,
            },
            "reference_time": now.isoformat(),
        }
        self.client.post("/api/v1/recovery/checkout-abandonment/analyze", json=payload)
        resp = self.client.get("/api/v1/analytics/summary")
        body = resp.json()
        self.assertIn("CHECKOUT_ABANDONMENT", body["by_root_cause"])

    def test_breakdown_by_root_cause_present(self) -> None:
        self._analyze("TXN-AN-2", "CUST-AN-2", 2000, "expired_payment_method")
        resp = self.client.get("/api/v1/analytics/summary")
        body = resp.json()
        self.assertIn("EXPIRED_PAYMENT_METHOD", body["by_root_cause"])

    def test_route_has_no_duplicated_aggregation_logic(self) -> None:
        import inspect
        from recoverx.api.routes import analytics as analytics_routes
        source = inspect.getsource(analytics_routes.get_analytics_summary)
        for token in ["total_revenue_at_risk +=", "for result in", "risk_score ="]:
            self.assertNotIn(token, source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
