"""API-level safety rules for the payment-link route and the signed webhook."""
import hashlib
import hmac
import json
import os
import unittest
from unittest import mock

import httpx
from fastapi.testclient import TestClient

from recoverx.api.app import app
from recoverx.api.agent_store import AGENT_RECENT_RESULTS
from recoverx.api.store import RECENT_CONTEXT, RECENT_RESULTS
from recoverx.payments import razorpay as rz
from recoverx.payments.store import PAYMENT_LINKS, SEEN_WEBHOOK_EVENTS

ENV = {"RAZORPAY_KEY_ID": "rzp_test_abc", "RAZORPAY_KEY_SECRET": "sec", "RAZORPAY_WEBHOOK_SECRET": "whsec", "RECOVERX_RATE_LIMIT_DISABLED": "1"}


def _payload(txn_id, failure_reason, amount=1800):
    return {
        "customer": {"customer_id": "C1", "segment": "regular", "past_success_count": 2, "past_failure_count": 0, "opted_out": False},
        "transaction": {
            "transaction_id": txn_id, "customer_id": "C1", "amount": amount, "currency": "INR",
            "payment_method": "card", "status": "failed", "failure_reason": failure_reason, "retry_count": 0,
        },
    }


class _Base(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        for store in (PAYMENT_LINKS, AGENT_RECENT_RESULTS, RECENT_CONTEXT, RECENT_RESULTS):
            store.clear()
        SEEN_WEBHOOK_EVENTS.clear()
        self.calls = []
        real_client = httpx.Client

        def handler(request):
            self.calls.append(request)
            body = json.loads(request.content)
            return httpx.Response(200, json={
                "id": "plink_1", "short_url": "https://rzp.io/i/xyz", "status": "created",
                "amount": body["amount"], "currency": body["currency"], "reference_id": body["reference_id"],
            })

        patcher = mock.patch.object(
            rz.httpx, "Client",
            lambda **kw: real_client(**{**kw, "transport": httpx.MockTransport(handler)}),
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, ENV)
        env.start()
        self.addCleanup(env.stop)

    def analyze(self, txn_id, reason, amount=1800):
        r = self.client.post("/api/v1/agent/analyze", json=_payload(txn_id, reason, amount))
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()


class TestPaymentLinkRoute(_Base):
    def test_allowed_case_creates_a_test_mode_link_once(self):
        self.analyze("TXN-A", "expired_payment_method")
        first = self.client.post("/api/v1/recovery/TXN-A/payment-link")
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["short_url"], "https://rzp.io/i/xyz")
        self.assertEqual(first.json()["mode"], "test")
        second = self.client.post("/api/v1/recovery/TXN-A/payment-link")
        self.assertEqual(second.json()["link_id"], first.json()["link_id"])
        self.assertEqual(len(self.calls), 1, "Razorpay must be called only once per transaction")
        self.assertEqual(json.loads(self.calls[0].content)["amount"], 180000)

    def test_non_link_action_is_refused_and_razorpay_not_called(self):
        self.analyze("TXN-B", "temporary_bank_failure")  # recommends RETRY_PAYMENT
        r = self.client.post("/api/v1/recovery/TXN-B/payment-link")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.calls, [])

    def test_case_waiting_for_human_approval_is_refused(self):
        self.analyze("TXN-C", "temporary_bank_failure", amount=90000)
        r = self.client.post("/api/v1/recovery/TXN-C/payment-link")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.calls, [])

    def test_unknown_transaction_is_404(self):
        self.assertEqual(self.client.post("/api/v1/recovery/NOPE/payment-link").status_code, 404)

    def test_missing_keys_give_503_not_a_crash(self):
        self.analyze("TXN-D", "expired_payment_method")
        with mock.patch.dict(os.environ, {"RAZORPAY_KEY_ID": "", "RAZORPAY_KEY_SECRET": ""}):
            self.assertEqual(self.client.post("/api/v1/recovery/TXN-D/payment-link").status_code, 503)

    def test_live_key_is_refused_with_503(self):
        self.analyze("TXN-E", "expired_payment_method")
        with mock.patch.dict(os.environ, {"RAZORPAY_KEY_ID": "rzp_live_zzz"}):
            r = self.client.post("/api/v1/recovery/TXN-E/payment-link")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(self.calls, [])

    def test_integrations_status_never_leaks_secrets(self):
        body = self.client.get("/api/v1/integrations/status").json()
        text = json.dumps(body)
        self.assertNotIn("sec", body["razorpay"])
        self.assertNotIn("whsec", text)
        self.assertNotIn("rzp_test_abc", text)
        self.assertTrue(body["razorpay"]["configured"])


class TestWebhook(_Base):
    def _post(self, event, event_id, secret="whsec"):
        raw = json.dumps(event).encode()
        sig = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        return self.client.post(
            "/api/v1/webhooks/razorpay", content=raw,
            headers={"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": event_id, "Content-Type": "application/json"},
        )

    def _paid_event(self, txn_id="TXN-W", link_id="plink_1"):
        return {"event": "payment_link.paid", "payload": {"payment_link": {"entity": {"id": link_id, "reference_id": txn_id, "status": "paid"}}}}

    def _make_link(self, txn_id="TXN-W"):
        self.analyze(txn_id, "expired_payment_method")
        self.assertEqual(self.client.post(f"/api/v1/recovery/{txn_id}/payment-link").status_code, 200)

    def test_valid_paid_event_marks_link_paid(self):
        self._make_link()
        r = self._post(self._paid_event(), "evt_1")
        self.assertEqual(r.json(), {"status": "ok"})
        record = self.client.get("/api/v1/recovery/TXN-W/payment-link").json()
        self.assertEqual(record["status"], "paid")
        self.assertIsNotNone(record["paid_at"])

    def test_bad_signature_is_rejected_and_changes_nothing(self):
        self._make_link()
        r = self._post(self._paid_event(), "evt_2", secret="wrong")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.get("/api/v1/recovery/TXN-W/payment-link").json()["status"], "created")

    def test_duplicate_event_is_ignored(self):
        self._make_link()
        self._post(self._paid_event(), "evt_3")
        self.assertEqual(self._post(self._paid_event(), "evt_3").json(), {"status": "duplicate_ignored"})

    def test_event_for_a_different_link_id_does_not_update_the_record(self):
        self._make_link()
        self._post(self._paid_event(link_id="plink_OTHER"), "evt_4")
        self.assertEqual(self.client.get("/api/v1/recovery/TXN-W/payment-link").json()["status"], "created")

    def test_unrelated_signed_event_is_acknowledged_and_ignored(self):
        self.assertEqual(self._post({"event": "payment.captured", "payload": {}}, "evt_5").json(), {"status": "ignored"})

    def test_missing_webhook_secret_gives_503(self):
        with mock.patch.dict(os.environ, {"RAZORPAY_WEBHOOK_SECRET": ""}):
            self.assertEqual(self._post(self._paid_event(), "evt_6").status_code, 503)


class TestWebhookAfterRestart(TestWebhook):
    """A webhook that arrives after the server restarted must still find its link."""

    def setUp(self):
        import tempfile
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {"RECOVERX_DB_PATH": os.path.join(tmp.name, "rx.db")})
        env.start()
        self.addCleanup(env.stop)

    def test_paid_webhook_after_restart_updates_persisted_link(self):
        self._make_link("TXN-R")
        # simulate a restart: process memory is gone, only the database file remains
        PAYMENT_LINKS._mem.clear()
        SEEN_WEBHOOK_EVENTS._mem.clear()
        AGENT_RECENT_RESULTS.clear()
        RECENT_CONTEXT.clear()

        self.assertEqual(self._post(self._paid_event("TXN-R"), "evt_restart").json(), {"status": "ok"})
        PAYMENT_LINKS._mem.clear()  # force the next read to come from disk
        record = self.client.get("/api/v1/recovery/TXN-R/payment-link").json()
        self.assertEqual(record["status"], "paid")
        # and a replay of the same event after another restart is still ignored
        SEEN_WEBHOOK_EVENTS._mem.clear()
        self.assertEqual(self._post(self._paid_event("TXN-R"), "evt_restart").json(), {"status": "duplicate_ignored"})


if __name__ == "__main__":
    unittest.main()
