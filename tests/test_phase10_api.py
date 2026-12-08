"""
Phase 10 API tests — approval endpoints only.
REQUIRES fastapi + pydantic + httpx. Run with:

    pip install -r requirements.txt
    python3 -m unittest tests.test_phase10_api -v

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
class TestPhase10ApprovalAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def _analyze_high_value(self, transaction_id: str, customer_id: str):
        payload = {
            "customer": {"customer_id": customer_id, "past_success_count": 8, "past_failure_count": 1, "opted_out": False},
            "transaction": {
                "transaction_id": transaction_id, "customer_id": customer_id, "amount": 80000,
                "status": "failed", "failure_reason": "temporary_bank_failure",
                "retry_count": 0, "payment_method": "card",
            },
        }
        return self.client.post("/api/v1/recovery/analyze", json=payload)

    def test_high_value_case_appears_in_pending_approvals(self) -> None:
        self._analyze_high_value("TXN-APR-1", "CUST-APR-1")
        resp = self.client.get("/api/v1/recovery/pending-approvals")
        self.assertEqual(resp.status_code, 200)
        ids = [item["transaction_id"] for item in resp.json()]
        self.assertIn("TXN-APR-1", ids)

    def test_approve_allows_the_original_recommendation(self) -> None:
        analyze_resp = self._analyze_high_value("TXN-APR-2", "CUST-APR-2")
        original_action = analyze_resp.json()["decision"]["recommended_action"]
        resp = self.client.post(
            "/api/v1/recovery/TXN-APR-2/approve",
            json={"approver": "ops-lead", "approved": True, "reason": "verified"},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["policy"]["final_action"], original_action)
        self.assertTrue(body["policy"]["allowed"])

    def test_reject_results_in_do_not_contact(self) -> None:
        self._analyze_high_value("TXN-APR-3", "CUST-APR-3")
        resp = self.client.post(
            "/api/v1/recovery/TXN-APR-3/approve",
            json={"approver": "ops-lead", "approved": False, "reason": "suspicious"},
        )
        body = resp.json()
        self.assertEqual(body["policy"]["final_action"], "DO_NOT_CONTACT")
        self.assertFalse(body["policy"]["allowed"])

    def test_approving_non_escalated_case_returns_conflict(self) -> None:
        payload = {
            "customer": {"customer_id": "CUST-APR-4", "past_success_count": 8, "past_failure_count": 1, "opted_out": False},
            "transaction": {
                "transaction_id": "TXN-APR-4", "customer_id": "CUST-APR-4", "amount": 2000,
                "status": "failed", "failure_reason": "temporary_bank_failure",
                "retry_count": 0, "payment_method": "card",
            },
        }
        self.client.post("/api/v1/recovery/analyze", json=payload)
        resp = self.client.post(
            "/api/v1/recovery/TXN-APR-4/approve",
            json={"approver": "ops-lead", "approved": True},
        )
        self.assertEqual(resp.status_code, 409)

    def test_approving_unknown_transaction_returns_404(self) -> None:
        resp = self.client.post(
            "/api/v1/recovery/TXN-NEVER-ANALYZED/approve",
            json={"approver": "ops-lead", "approved": True},
        )
        self.assertEqual(resp.status_code, 404)

    def test_approval_route_has_no_duplicated_business_logic(self) -> None:
        import inspect
        from recoverx.api.routes import recovery as recovery_routes
        source = inspect.getsource(recovery_routes.approve_or_reject)
        for token in ["HIGH_VALUE_THRESHOLD", "MAX_AUTOMATED_RETRIES", "risk_score ="]:
            self.assertNotIn(token, source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
