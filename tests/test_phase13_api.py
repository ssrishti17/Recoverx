"""
Phase 13 API tests — evaluation endpoint only.
REQUIRES fastapi + pydantic + httpx. Run with:

    pip install -r requirements.txt
    python3 -m unittest tests.test_phase13_api -v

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
class TestPhase13EvaluationAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_default_report(self) -> None:
        resp = self.client.get("/api/v1/evaluation/report")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["total_cases"], 1000)

    def test_custom_n_and_seed(self) -> None:
        resp = self.client.get("/api/v1/evaluation/report?n=500&seed=7")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["total_cases"], 500)

    def test_same_seed_is_deterministic_across_requests(self) -> None:
        resp_a = self.client.get("/api/v1/evaluation/report?n=300&seed=99")
        resp_b = self.client.get("/api/v1/evaluation/report?n=300&seed=99")
        self.assertEqual(
            resp_a.json()["recoverx_net_recovered"], resp_b.json()["recoverx_net_recovered"]
        )

    def test_policy_breakdown_present(self) -> None:
        resp = self.client.get("/api/v1/evaluation/report?n=500")
        body = resp.json()
        self.assertGreater(len(body["recoverx_by_policy_decision"]), 0)

    def test_zero_or_negative_n_rejected(self) -> None:
        resp = self.client.get("/api/v1/evaluation/report?n=0")
        self.assertGreaterEqual(resp.status_code, 400)
        self.assertLess(resp.status_code, 500)

    def test_excessive_n_rejected(self) -> None:
        resp = self.client.get("/api/v1/evaluation/report?n=999999999")
        self.assertGreaterEqual(resp.status_code, 400)
        self.assertLess(resp.status_code, 500)

    def test_route_has_no_duplicated_aggregation_logic(self) -> None:
        import inspect
        from recoverx.api.routes import evaluation as evaluation_routes
        source = inspect.getsource(evaluation_routes.get_evaluation_report)
        for token in ["total_revenue_at_risk +=", "for transaction, customer in", "run_recovery_pipeline("]:
            self.assertNotIn(token, source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
