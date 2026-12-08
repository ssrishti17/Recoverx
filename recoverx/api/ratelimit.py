"""Small in-memory, per-client rate limiter for the endpoints that cost money or CPU.

Protects a public deployment from strangers running up the LLM bill, spamming
Razorpay link creation, or hammering the batch evaluation. Fixed budgets per
client per minute:

    analyze       30/min   (POST /agent/analyze, may call the LLM)
    payment_link  10/min   (POST /recovery/{id}/payment-link, calls Razorpay)
    evaluation     5/min   (GET  /agent/evaluation/report, CPU heavy)

Behind a reverse proxy (Render, Fly, nginx) set RECOVERX_TRUST_PROXY=1 so the
client IP is read from X-Forwarded-For; otherwise every visitor would share the
proxy's address. Set RECOVERX_RATE_LIMIT_DISABLED=1 to switch it off (tests).

Limits are per process and reset on restart. This is abuse protection for a
demo, not a substitute for authentication.
"""
import os
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

WINDOW_SECONDS = 60.0
DEFAULT_LIMITS = {"analyze": 30, "payment_link": 10, "evaluation": 5}

_HITS: dict[tuple[str, str], deque] = defaultdict(deque)


def _client_id(request: Request) -> str:
    if os.getenv("RECOVERX_TRUST_PROXY") == "1":
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def reset() -> None:
    _HITS.clear()


def rate_limit(bucket: str):
    """FastAPI dependency factory: `dependencies=[Depends(rate_limit("analyze"))]`."""

    def dependency(request: Request) -> None:
        if os.getenv("RECOVERX_RATE_LIMIT_DISABLED") == "1":
            return
        limit = int(os.getenv(f"RECOVERX_RATE_LIMIT_{bucket.upper()}", DEFAULT_LIMITS[bucket]))
        now = time.monotonic()
        hits = _HITS[(bucket, _client_id(request))]
        while hits and now - hits[0] > WINDOW_SECONDS:
            hits.popleft()
        if len(hits) >= limit:
            retry_after = max(1, int(WINDOW_SECONDS - (now - hits[0])) + 1)
            raise HTTPException(
                status_code=429,
                detail=f"Too many requests. Try again in about {retry_after}s.",
                headers={"Retry-After": str(retry_after)},
            )
        hits.append(now)

    return dependency
