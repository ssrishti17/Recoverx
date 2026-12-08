"""
Razorpay Test Mode routes: create a Payment Link for an allowed recovery case,
receive the signed webhook, and report what is configured.

Safety order, enforced here and tested:
  1. the case must exist and its EFFECTIVE final action (after Policy and, for
     agent runs, Guardrails) must be SEND_PAYMENT_LINK and allowed;
  2. cases still waiting for human approval are refused;
  3. only then is Razorpay called, with Test Mode keys only;
  4. one link per transaction (repeat calls return the existing link).
The AI agent has no path to this route.
"""
import os
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request

from recoverx.agent.provider import get_default_provider
from recoverx.api.agent_store import AGENT_RECENT_RESULTS
from recoverx.api.ratelimit import rate_limit
from recoverx.api.store import RECENT_CONTEXT, RECENT_RESULTS
from recoverx.decision.engine import SEND_PAYMENT_LINK
from recoverx.payments.razorpay import (
    RazorpayApiError,
    RazorpayClient,
    RazorpayConfigError,
    razorpay_status,
    verify_webhook_signature,
)
from recoverx.payments.store import PAYMENT_LINKS, SEEN_WEBHOOK_EVENTS

router = APIRouter(prefix="/api/v1", tags=["razorpay"])


def _effective_action(transaction_id: str):
    """Return (final_action, allowed, escalation_required) for the newest result, or None."""
    agent_result = AGENT_RECENT_RESULTS.get(transaction_id)
    plain_result = RECENT_RESULTS.get(transaction_id)

    if agent_result is not None and plain_result is None:
        g, p = agent_result.guardrails, agent_result.policy
        if g.narrowed:
            return g.final_action, g.allowed, g.final_action == "ESCALATE_TO_HUMAN"
        return p.final_action, p.allowed, p.escalation_required
    if plain_result is not None:
        p = plain_result.policy
        return p.final_action, p.allowed, p.escalation_required
    return None


@router.get("/integrations/status")
def integrations_status() -> dict:
    provider = get_default_provider()
    return {
        "llm": {"provider": provider.name, "live": provider.name == "openai"},
        "razorpay": razorpay_status(),
        "simulation_only_without_keys": True,
    }


@router.post("/recovery/{transaction_id}/payment-link", dependencies=[Depends(rate_limit("payment_link"))])
def create_recovery_payment_link(transaction_id: str) -> dict:
    existing = PAYMENT_LINKS.get(transaction_id)
    if existing is not None:
        return existing

    effective = _effective_action(transaction_id)
    context = RECENT_CONTEXT.get(transaction_id)
    if effective is None or context is None:
        raise HTTPException(status_code=404, detail=f"No analyzed case found for transaction_id {transaction_id!r}.")

    final_action, allowed, escalation_required = effective
    if escalation_required:
        raise HTTPException(status_code=409, detail="This case is waiting for human approval; no payment link can be created yet.")
    if not allowed or final_action != SEND_PAYMENT_LINK:
        raise HTTPException(
            status_code=409,
            detail=f"Policy/guardrails did not allow a payment link for this case (final action: {final_action}).",
        )

    transaction, _customer = context
    try:
        client = RazorpayClient.from_env()
    except RazorpayConfigError as exc:
        raise HTTPException(status_code=503, detail=f"Razorpay Test Mode is not configured: {exc}")

    try:
        link = client.create_payment_link(
            amount=transaction.amount,
            currency=transaction.currency,
            reference_id=transaction.transaction_id,
            description=f"Complete your payment (ref {transaction.transaction_id})",
        )
    except RazorpayApiError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    record = {
        "transaction_id": transaction_id,
        "link_id": link.link_id,
        "short_url": link.short_url,
        "status": link.status,
        "amount": transaction.amount,
        "currency": link.currency,
        "mode": "test",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "paid_at": None,
    }
    PAYMENT_LINKS[transaction_id] = record
    return record


@router.get("/recovery/{transaction_id}/payment-link")
def get_recovery_payment_link(transaction_id: str) -> dict:
    record = PAYMENT_LINKS.get(transaction_id)
    if record is None:
        raise HTTPException(status_code=404, detail="No payment link has been created for this transaction.")
    return record


@router.post("/webhooks/razorpay")
async def razorpay_webhook(request: Request) -> dict:
    secret = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")
    if not secret:
        raise HTTPException(status_code=503, detail="RAZORPAY_WEBHOOK_SECRET is not configured.")

    raw_body = await request.body()
    if not verify_webhook_signature(raw_body, request.headers.get("X-Razorpay-Signature"), secret):
        raise HTTPException(status_code=400, detail="Invalid webhook signature.")

    event_id = request.headers.get("X-Razorpay-Event-Id")
    if event_id and event_id in SEEN_WEBHOOK_EVENTS:
        return {"status": "duplicate_ignored"}

    try:
        event = await request.json()
        event_name = event.get("event", "")
        entity = event["payload"]["payment_link"]["entity"]
        reference_id = entity.get("reference_id")
    except (ValueError, KeyError, TypeError, AttributeError):
        # A validly signed event that is not a payment_link event: acknowledge, do nothing.
        if event_id:
            SEEN_WEBHOOK_EVENTS.add(event_id)
        return {"status": "ignored"}

    record = PAYMENT_LINKS.get(reference_id) if reference_id else None
    if record is not None and entity.get("id") == record["link_id"]:
        if event_name == "payment_link.paid":
            record["status"] = "paid"
            record["paid_at"] = datetime.now(timezone.utc).isoformat()
            PAYMENT_LINKS.save(reference_id)
        elif event_name in ("payment_link.expired", "payment_link.cancelled"):
            record["status"] = event_name.split(".", 1)[1]
            PAYMENT_LINKS.save(reference_id)

    if event_id:
        SEEN_WEBHOOK_EVENTS.add(event_id)
    return {"status": "ok"}
