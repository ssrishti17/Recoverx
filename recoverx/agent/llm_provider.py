"""
Real LLM reasoning provider (OpenAI-compatible Chat Completions API).

This is the ONLY module in `recoverx/agent/` that touches the network. It is
loaded lazily by `get_default_provider()` and only when
`RECOVERX_LLM_PROVIDER=openai` and `RECOVERX_LLM_API_KEY` are both set, so the
default build, every default test and the Docker image stay offline.

What the model is allowed to do — and not do
--------------------------------------------
The LLM writes ONE thing: the short free-text `reasoning` narrative. It is
handed the already-computed diagnosis, confidence, evidence and recommended
action as FACTS and told to explain them. It never chooses the diagnosis, the
confidence or the action; those come from the deterministic engines and flow
on to the Policy and Guardrail layers untouched.

Because a model can still ignore instructions, its output is validated before
use. The narrative is rejected (and the deterministic narrative is used
instead) when it is empty, too long, mentions a recovery action that is not
the recommended one or one of the scored alternatives, or the API call fails,
times out or returns a non-200. A failure here can never block or alter a
recovery decision — it only downgrades the wording.
"""
import os
import re
from typing import Optional

import httpx

from recoverx.agent.provider import DeterministicReasoningProvider, ReasoningProvider
from recoverx.decision.engine import ALL_ACTIONS, DecisionResult
from recoverx.diagnosis.engine import DiagnosisResult
from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.risk_engine.engine import RiskAssessment

DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_TIMEOUT_SECONDS = 8.0
MAX_NARRATIVE_CHARS = 700
MIN_NARRATIVE_CHARS = 20

SYSTEM_PROMPT = (
    "You write the short 'reasoning' note for a payment-recovery assistant used by "
    "online merchants. You are given FACTS that were already decided by deterministic "
    "software: the diagnosis, its confidence, the evidence and the recommended action. "
    "Explain, in 2-3 plain sentences, why that recommendation makes sense. Rules: "
    "(1) do not change, doubt or replace the diagnosis, confidence or recommended action; "
    "(2) do not suggest any other action; "
    "(3) use only the facts provided and do not invent customer details, numbers or events; "
    "(4) no markdown, no bullet points, no greetings."
)


def _facts_block(
    transaction: Transaction,
    customer: Optional[Customer],
    risk: RiskAssessment,
    diagnosis: DiagnosisResult,
    decision: DecisionResult,
) -> str:
    lines = [
        f"transaction_id: {transaction.transaction_id}",
        f"amount: {transaction.amount} {transaction.currency}",
        f"payment_method: {transaction.payment_method}",
        f"failure_reason: {transaction.failure_reason}",
        f"retry_count: {transaction.retry_count}",
        f"risk_level: {risk.risk_level} (score {risk.risk_score})",
        f"diagnosis: {diagnosis.root_cause}",
        f"diagnosis_confidence: {round(diagnosis.confidence * 100)}%",
        "evidence:",
        *[f"  - {item}" for item in diagnosis.evidence],
        f"recommended_action: {decision.recommended_action}",
        f"estimated_recovery_probability: {round(decision.recovery_probability * 100)}%",
    ]
    if customer is not None:
        lines.append(
            f"customer_history: {customer.previous_successes} previous successes, "
            f"{customer.previous_failures} previous failures"
        )
    return "\n".join(lines)


def validate_narrative(text: str, decision: DecisionResult) -> Optional[str]:
    """Return the cleaned narrative, or None if it must be rejected."""
    cleaned = " ".join((text or "").split())
    if len(cleaned) < MIN_NARRATIVE_CHARS or len(cleaned) > MAX_NARRATIVE_CHARS:
        return None

    allowed = {decision.recommended_action} | {alt.action for alt in decision.alternatives}
    for token in re.findall(r"[A-Z][A-Z_]{3,}", cleaned):
        if token in ALL_ACTIONS and token not in allowed:
            return None
    return cleaned


class OpenAIReasoningProvider(ReasoningProvider):
    """Narrative-only LLM provider with a deterministic fallback."""

    name = "openai"

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_MODEL,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        transport: Optional[httpx.BaseTransport] = None,
    ) -> None:
        if not api_key:
            raise ValueError("OpenAIReasoningProvider requires a non-empty api_key.")
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._transport = transport
        self._fallback = DeterministicReasoningProvider()
        # Set after every call so the API response says honestly which path produced the text.
        self.last_error: Optional[str] = None

    @classmethod
    def from_env(cls) -> "OpenAIReasoningProvider":
        return cls(
            api_key=os.getenv("RECOVERX_LLM_API_KEY", ""),
            model=os.getenv("RECOVERX_LLM_MODEL", DEFAULT_MODEL),
            base_url=os.getenv("RECOVERX_LLM_BASE_URL", DEFAULT_BASE_URL),
        )

    def generate_reasoning(
        self,
        transaction: Transaction,
        customer: Optional[Customer],
        risk: RiskAssessment,
        diagnosis: DiagnosisResult,
        decision: DecisionResult,
    ) -> str:
        self.last_error = None
        self.name = "openai"
        try:
            narrative = self._call_model(transaction, customer, risk, diagnosis, decision)
        except Exception as exc:  # network, timeout, bad JSON, anything: never break the pipeline
            return self._use_fallback(f"llm call failed: {type(exc).__name__}", transaction, customer, risk, diagnosis, decision)

        valid = validate_narrative(narrative, decision)
        if valid is None:
            return self._use_fallback("llm output rejected by validation", transaction, customer, risk, diagnosis, decision)
        return valid

    def _use_fallback(self, reason, transaction, customer, risk, diagnosis, decision) -> str:
        self.last_error = reason
        self.name = "deterministic-fallback"
        return self._fallback.generate_reasoning(transaction, customer, risk, diagnosis, decision)

    def _call_model(self, transaction, customer, risk, diagnosis, decision) -> str:
        payload = {
            "model": self._model,
            "temperature": 0.2,
            "max_tokens": 220,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": _facts_block(transaction, customer, risk, diagnosis, decision)},
            ],
        }
        headers = {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}
        with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
            response = client.post(f"{self._base_url}/chat/completions", json=payload, headers=headers)
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]
