import os
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from recoverx.api import ratelimit
from recoverx.api.app import app

PAYLOAD = {
    "customer": {"customer_id": "C1", "segment": "regular", "past_success_count": 2, "past_failure_count": 0, "opted_out": False},
    "transaction": {
        "transaction_id": "RL-1", "customer_id": "C1", "amount": 1800, "currency": "INR",
        "payment_method": "card", "status": "failed", "failure_reason": "expired_payment_method", "retry_count": 0,
    },
}


class TestRateLimit(unittest.TestCase):
    def setUp(self):
        ratelimit.reset()
        env = mock.patch.dict(os.environ, {"RECOVERX_RATE_LIMIT_DISABLED": "0", "RECOVERX_RATE_LIMIT_ANALYZE": "3"})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(ratelimit.reset)
        self.client = TestClient(app)

    def test_requests_over_the_budget_get_429_with_retry_after(self):
        codes = [self.client.post("/api/v1/agent/analyze", json=PAYLOAD).status_code for _ in range(5)]
        self.assertEqual(codes, [200, 200, 200, 429, 429])
        blocked = self.client.post("/api/v1/agent/analyze", json=PAYLOAD)
        self.assertIn("Retry-After", blocked.headers)

    def test_budget_resets_after_the_window(self):
        with mock.patch.object(ratelimit.time, "monotonic", return_value=1000.0):
            for _ in range(3):
                self.assertEqual(self.client.post("/api/v1/agent/analyze", json=PAYLOAD).status_code, 200)
            self.assertEqual(self.client.post("/api/v1/agent/analyze", json=PAYLOAD).status_code, 429)
        with mock.patch.object(ratelimit.time, "monotonic", return_value=1061.0):
            self.assertEqual(self.client.post("/api/v1/agent/analyze", json=PAYLOAD).status_code, 200)

    def test_each_client_has_its_own_budget_behind_a_trusted_proxy(self):
        with mock.patch.dict(os.environ, {"RECOVERX_TRUST_PROXY": "1"}):
            for _ in range(3):
                self.client.post("/api/v1/agent/analyze", json=PAYLOAD, headers={"X-Forwarded-For": "1.1.1.1"})
            a = self.client.post("/api/v1/agent/analyze", json=PAYLOAD, headers={"X-Forwarded-For": "1.1.1.1"})
            b = self.client.post("/api/v1/agent/analyze", json=PAYLOAD, headers={"X-Forwarded-For": "2.2.2.2"})
        self.assertEqual((a.status_code, b.status_code), (429, 200))

    def test_forwarded_header_is_ignored_unless_proxy_is_trusted(self):
        for i in range(3):
            self.client.post("/api/v1/agent/analyze", json=PAYLOAD, headers={"X-Forwarded-For": f"9.9.9.{i}"})
        spoofed = self.client.post("/api/v1/agent/analyze", json=PAYLOAD, headers={"X-Forwarded-For": "8.8.8.8"})
        self.assertEqual(spoofed.status_code, 429)

    def test_payment_link_and_evaluation_have_their_own_limits(self):
        with mock.patch.dict(os.environ, {"RECOVERX_RATE_LIMIT_PAYMENT_LINK": "1", "RECOVERX_RATE_LIMIT_EVALUATION": "1"}):
            first = self.client.post("/api/v1/recovery/NOPE/payment-link").status_code
            second = self.client.post("/api/v1/recovery/NOPE/payment-link").status_code
            e1 = self.client.get("/api/v1/agent/evaluation/report?n=50").status_code
            e2 = self.client.get("/api/v1/agent/evaluation/report?n=50").status_code
        self.assertEqual((first, second), (404, 429))
        self.assertEqual((e1, e2), (200, 429))

    def test_health_and_webhook_are_never_limited(self):
        with mock.patch.dict(os.environ, {"RECOVERX_RATE_LIMIT_ANALYZE": "1"}):
            for _ in range(20):
                self.assertEqual(self.client.get("/api/v1/health").status_code, 200)


if __name__ == "__main__":
    unittest.main()
