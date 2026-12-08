"""Razorpay Test Mode client + webhook signature verification (mocked HTTP only)."""
import hashlib
import hmac
import json
import unittest

import httpx

from recoverx.payments.razorpay import (
    RazorpayApiError,
    RazorpayClient,
    RazorpayConfigError,
    to_paise,
    verify_webhook_signature,
)


def _client(handler):
    return RazorpayClient("rzp_test_abc", "secret", transport=httpx.MockTransport(handler))


class TestClientConfig(unittest.TestCase):
    def test_live_keys_are_refused(self):
        with self.assertRaises(RazorpayConfigError):
            RazorpayClient("rzp_live_abc", "secret")

    def test_missing_keys_are_refused(self):
        with self.assertRaises(RazorpayConfigError):
            RazorpayClient("", "")

    def test_to_paise_rounds_correctly(self):
        self.assertEqual(to_paise(1800), 180000)
        self.assertEqual(to_paise(19.99), 1999)
        self.assertEqual(to_paise(0.1 + 0.2), 30)


class TestCreatePaymentLink(unittest.TestCase):
    def test_request_shape_and_parsing(self):
        seen = {}

        def handler(request):
            seen["url"] = str(request.url)
            seen["auth"] = request.headers["authorization"]
            seen["body"] = json.loads(request.content)
            return httpx.Response(200, json={
                "id": "plink_123", "short_url": "https://rzp.io/i/abc", "status": "created",
                "amount": 180000, "currency": "INR", "reference_id": "TXN-1",
            })

        link = _client(handler).create_payment_link(1800, "INR", "TXN-1", "Complete your payment", now=1_000_000)
        self.assertEqual(seen["url"], "https://api.razorpay.com/v1/payment_links")
        self.assertTrue(seen["auth"].startswith("Basic "))
        self.assertEqual(seen["body"]["amount"], 180000)
        self.assertEqual(seen["body"]["reference_id"], "TXN-1")
        self.assertEqual(seen["body"]["expire_by"], 1_000_000 + 24 * 3600)
        self.assertFalse(seen["body"]["accept_partial"])
        self.assertEqual(link.link_id, "plink_123")
        self.assertEqual(link.short_url, "https://rzp.io/i/abc")

    def test_api_error_is_wrapped(self):
        def handler(request):
            return httpx.Response(400, json={"error": {"description": "Amount too low"}})
        with self.assertRaises(RazorpayApiError) as ctx:
            _client(handler).create_payment_link(1, "INR", "T", "d")
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("Amount too low", str(ctx.exception))

    def test_network_failure_is_wrapped(self):
        def handler(request):
            raise httpx.ConnectError("down")
        with self.assertRaises(RazorpayApiError):
            _client(handler).create_payment_link(100, "INR", "T", "d")

    def test_non_positive_amount_is_rejected_before_any_call(self):
        def handler(request):
            raise AssertionError("must not be called")
        with self.assertRaises(RazorpayApiError):
            _client(handler).create_payment_link(0, "INR", "T", "d")


class TestWebhookSignature(unittest.TestCase):
    BODY = b'{"event":"payment_link.paid"}'

    def _sig(self, body, secret):
        return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

    def test_valid_signature_passes(self):
        self.assertTrue(verify_webhook_signature(self.BODY, self._sig(self.BODY, "s3"), "s3"))

    def test_wrong_secret_tampered_body_and_missing_signature_fail(self):
        good = self._sig(self.BODY, "s3")
        self.assertFalse(verify_webhook_signature(self.BODY, good, "other"))
        self.assertFalse(verify_webhook_signature(self.BODY + b" ", good, "s3"))
        self.assertFalse(verify_webhook_signature(self.BODY, None, "s3"))
        self.assertFalse(verify_webhook_signature(self.BODY, good, ""))


if __name__ == "__main__":
    unittest.main()
