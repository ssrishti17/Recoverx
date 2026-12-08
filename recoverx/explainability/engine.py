"""
"Why did the agent choose this?" explainability engine (Phase 15, Part 2).

Answers exactly the question the spec poses: for a given transaction, why did
RecoverX choose (or refuse to take) the final action?

    DiagnosisResult + DecisionResult + GuardrailResult
                            |
                        explain()
                            |
                    ExplanationResult

Every reason string is built directly from a real, already-computed field —
a `GuardrailCheck.message` (itself derived from real transaction/customer/
decision data — see `recoverx/guardrails/engine.py`), `DiagnosisResult.explanation`,
or `DecisionResult.reason`. Nothing here invents an evidence line, a
probability, or an action that was not already produced upstream. The
`selected_action` is always `GuardrailResult.final_action` — the actual
action the pipeline will run/skip — not necessarily the AI Agent's raw
recommendation, so this explanation is truthful even when guardrails
overrode the AI (see Part 3).
"""
from typing import Optional

from recoverx.diagnosis.engine import DiagnosisResult
from recoverx.decision.engine import DecisionResult
from recoverx.guardrails.models import GuardrailResult
from recoverx.explainability.models import AlternativeScore, ExplanationResult


def _headline(selected_action: str, stopped: bool) -> str:
    if stopped:
        return "Why was this stopped?"
    readable = selected_action.replace("_", " ").title()
    return f"Why {readable}?"


def _build_alternatives(decision: DecisionResult, guardrail: GuardrailResult) -> list[AlternativeScore]:
    candidates: dict[str, float] = {decision.recommended_action: decision.recovery_probability}
    for alt in decision.alternatives:
        candidates.setdefault(alt.action, alt.recovery_probability)

    ranked = sorted(candidates.items(), key=lambda item: item[1], reverse=True)
    alternatives = [
        AlternativeScore(action=action, score=score, selected=(action == guardrail.final_action))
        for action, score in ranked
    ]

    if guardrail.final_action not in candidates:
        alternatives.append(
            AlternativeScore(
                action=guardrail.final_action,
                score=0.0,
                selected=True,
                note=(
                    "Not one of the AI agent's ranked candidates — the deterministic "
                    "policy/guardrail layer overrode the recommendation."
                ),
            )
        )
    return alternatives


def explain(
    diagnosis: DiagnosisResult,
    decision: DecisionResult,
    guardrail: GuardrailResult,
) -> ExplanationResult:
    """
    Build a structured, traceable explanation of the final action for one
    transaction. Never mutates any input.
    """
    if guardrail.stopped:
        reasons = [f"✗ {check.message}" for check in guardrail.checks if not check.passed]
        if not reasons:
            reasons = [
                f"✗ Pipeline stopped"
                + (f" (reason: {guardrail.stop_reason})" if guardrail.stop_reason else ".")
            ]
    else:
        reasons = [f"✓ {check.message}" for check in guardrail.checks if check.passed]
        reasons.append(f"✓ {diagnosis.explanation}")
        reasons.append(f"✓ {decision.reason}")

    return ExplanationResult(
        transaction_id=diagnosis.transaction_id,
        headline=_headline(guardrail.final_action, guardrail.stopped),
        selected_action=guardrail.final_action,
        stopped=guardrail.stopped,
        stop_reason=guardrail.stop_reason,
        reasons=reasons,
        alternatives=_build_alternatives(decision, guardrail),
    )
