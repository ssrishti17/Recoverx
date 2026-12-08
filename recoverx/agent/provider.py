"""
Reasoning provider interface (Phase 15).

The AI Agent (`recoverx/agent/engine.py`) delegates ONLY the free-text
"reasoning" narrative to a pluggable provider behind this interface — never
the diagnosis, the confidence, the evidence, or the recommended action.
Those four always come straight from the existing, verified Diagnosis Engine
(Phase 3) and Decision Engine (Phase 4); no provider is ever allowed to
override them. This is what keeps "AI recommends; deterministic guardrails
control what the AI is allowed to do" true even at the reasoning-text layer.

Two providers exist:

  - `DeterministicReasoningProvider` — the default and, in this build, the
    ONLY provider that actually runs. Builds a reproducible, evidence-based
    sentence from the real DiagnosisResult/DecisionResult it is given. No
    randomness, no network, no API key, works fully offline.

  - `OpenAIReasoningProvider` (`recoverx/agent/llm_provider.py`) — a real LLM
    call, used only when `RECOVERX_LLM_PROVIDER=openai` and
    `RECOVERX_LLM_API_KEY` are set. It writes the narrative only, its output
    is validated, and any failure falls back to the deterministic narrative
    (the response's `provider` field says which one actually produced the text).

By default, in every default test and in the default Docker run, only the
deterministic provider runs — no network, no key needed.
"""
import os
from abc import ABC, abstractmethod
from typing import Optional

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.risk_engine.engine import RiskAssessment
from recoverx.diagnosis.engine import DiagnosisResult, NO_ACTIVE_FAILURE
from recoverx.decision.engine import DecisionResult


class ReasoningProvider(ABC):
    """A pluggable source of the AI Agent's free-text reasoning narrative."""

    name: str = "unknown"

    @abstractmethod
    def generate_reasoning(
        self,
        transaction: Transaction,
        customer: Optional[Customer],
        risk: RiskAssessment,
        diagnosis: DiagnosisResult,
        decision: DecisionResult,
    ) -> str:
        """Return one deterministic, human-readable reasoning sentence/paragraph."""
        raise NotImplementedError


class DeterministicReasoningProvider(ReasoningProvider):
    """
    Default, offline, no-network reasoning provider. Same input always
    produces the same narrative — this is a template filled in from the
    actual RiskAssessment / DiagnosisResult / DecisionResult fields it is
    given, never a random or hardcoded string.
    """

    name = "deterministic"

    def generate_reasoning(
        self,
        transaction: Transaction,
        customer: Optional[Customer],
        risk: RiskAssessment,
        diagnosis: DiagnosisResult,
        decision: DecisionResult,
    ) -> str:
        if diagnosis.root_cause == NO_ACTIVE_FAILURE:
            return (
                "Transaction "
                f"{transaction.transaction_id} already succeeded, so there is nothing to "
                "recover; the agent recommends no action."
            )

        history_clause = ""
        if customer is not None:
            total = customer.previous_successes + customer.previous_failures
            if total > 0:
                history_clause = (
                    f" The customer's history ({customer.previous_successes} previous "
                    f"successes, {customer.previous_failures} previous failures) was factored "
                    "into both the diagnosis and the recovery-probability estimate."
                )

        confidence_pct = round(diagnosis.confidence * 100)
        probability_pct = round(decision.recovery_probability * 100)

        sentence = (
            f"The failure was diagnosed as {diagnosis.root_cause} with {confidence_pct}% "
            f"confidence, based on {len(diagnosis.evidence)} piece(s) of evidence drawn "
            f"directly from this transaction and customer record.{history_clause} "
            f"Given that diagnosis, {decision.recommended_action} has the highest expected "
            f"net recovery among the actions considered (estimated {probability_pct}% "
            f"recovery probability), so the agent recommends it — subject to whatever the "
            f"deterministic policy and guardrail layers ultimately allow."
        )
        return sentence


def get_default_provider() -> ReasoningProvider:
    """
    Select the reasoning provider for this process.

    Defaults to the deterministic, offline provider. The real LLM provider is
    used ONLY when `RECOVERX_LLM_PROVIDER=openai` AND `RECOVERX_LLM_API_KEY`
    are both set in the environment (never hardcoded, never committed). If the
    provider is requested but no key is present, this falls back to the
    deterministic provider rather than failing a request.

    The LLM module is imported by name at call time so this file (and the
    whole deterministic core) keeps zero network imports.
    """
    import importlib

    provider_name = os.getenv("RECOVERX_LLM_PROVIDER", "deterministic").strip().lower()
    if provider_name in ("openai",) and os.getenv("RECOVERX_LLM_API_KEY"):
        module = importlib.import_module("recoverx.agent.llm_provider")
        return module.OpenAIReasoningProvider.from_env()
    return DeterministicReasoningProvider()
