"""
Razorpay Test Mode integration: Payment Links + webhook verification.

Scope, on purpose
-----------------
* TEST MODE ONLY. `RazorpayClient` refuses any key id that does not start with
  `rzp_test_`, so a live key can never be used by accident. No real money moves.
* Only ONE Razorpay call is made: create a Payment Link
  (https://razorpay.com/docs/api/payments/payment-links/create-standard/).
* The client is only ever called from `recoverx/api/routes/payments.py`, after
  the deterministic Policy and Guardrail layers have allowed a SEND_PAYMENT_LINK
  action. The AI agent can never trigger it.
* Keys are read from the environment (RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET,
  RAZORPAY_WEBHOOK_SECRET). Nothing is hardcoded or logged.
"""
import hashlib
import hmac
import os
import time
from dataclasses import dataclass
from typing import Optional

import httpx

BASE_URL = "https://api.razorpay.com/v1"
TEST_KEY_PREFIX = "rzp_test_"
LINK_EXPIRY_SECONDS = 24 * 60 * 60  # Razorpay requires expire_by to be at least 15 minutes ahead
DEFAULT_TIMEOUT_SECONDS = 10.0


class RazorpayConfigError(Exception):
    """Keys are missing or are not Test Mode keys."""


class RazorpayApiError(Exception):
    """Razorpay returned an error or could not be reached."""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class PaymentLink:
    link_id: str
    short_url: str
    status: str
    amount_paise: int
    currency: str
    reference_id: str


def to_paise(amount: float) -> int:
    """Convert a rupee-style amount to the integer minor unit Razorpay expects."""
    return int(round(float(amount) * 100))


class RazorpayClient:
    def __init__(
        self,
        key_id: str,
        key_secret: str,
        transport: Optional[httpx.BaseTransport] = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        if not key_id or not key_secret:
            raise RazorpayConfigError("RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET must both be set.")
        if not key_id.startswith(TEST_KEY_PREFIX):
            raise RazorpayConfigError(
                "Only Razorpay Test Mode keys (rzp_test_...) are accepted. Live keys are refused on purpose."
            )
        self._auth = (key_id, key_secret)
        self._transport = transport
        self._timeout = timeout

    @classmethod
    def from_env(cls) -> "RazorpayClient":
        return cls(os.getenv("RAZORPAY_KEY_ID", ""), os.getenv("RAZORPAY_KEY_SECRET", ""))

    def create_payment_link(
        self,
        amount: float,
        currency: str,
        reference_id: str,
        description: str,
        now: Optional[float] = None,
    ) -> PaymentLink:
        amount_paise = to_paise(amount)
        if amount_paise <= 0:
            raise RazorpayApiError("Amount must be positive.")
        payload = {
            "amount": amount_paise,
            "currency": currency,
            "accept_partial": False,
            "reference_id": reference_id,
            "description": description[:2000],
            "expire_by": int((now if now is not None else time.time()) + LINK_EXPIRY_SECONDS),
            "reminder_enable": False,
            "notes": {"source": "recoverx", "transaction_id": reference_id},
        }
        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport, auth=self._auth) as client:
                response = client.post(f"{BASE_URL}/payment_links", json=payload)
        except httpx.HTTPError as exc:
            raise RazorpayApiError(f"Could not reach Razorpay: {type(exc).__name__}") from exc

        if response.status_code >= 400:
            description_text = ""
            try:
                description_text = response.json().get("error", {}).get("description", "")
            except ValueError:
                pass
            raise RazorpayApiError(
                f"Razorpay rejected the request ({response.status_code}). {description_text}".strip(),
                status_code=response.status_code,
            )

        body = response.json()
        return PaymentLink(
            link_id=body["id"],
            short_url=body["short_url"],
            status=body.get("status", "created"),
            amount_paise=int(body.get("amount", amount_paise)),
            currency=body.get("currency", currency),
            reference_id=body.get("reference_id", reference_id),
        )


def verify_webhook_signature(raw_body: bytes, signature: Optional[str], secret: str) -> bool:
    """Razorpay signs the raw request body with HMAC-SHA256 (hex). Constant-time compare."""
    if not signature or not secret:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def razorpay_status() -> dict:
    """What is configured, without ever returning a secret."""
    key_id = os.getenv("RAZORPAY_KEY_ID", "")
    return {
        "configured": bool(key_id and os.getenv("RAZORPAY_KEY_SECRET")) and key_id.startswith(TEST_KEY_PREFIX),
        "mode": "test",
        "webhook_secret_set": bool(os.getenv("RAZORPAY_WEBHOOK_SECRET")),
    }
