import type { GuardrailResultResponse } from "../types/agent";
import StatusPill from "./StatusPill";
import { actionLabel, guardrailTone } from "../utils/format";

interface GuardrailChecklistProps {
  guardrails: GuardrailResultResponse;
}

export default function GuardrailChecklist({ guardrails }: GuardrailChecklistProps) {
  const tone = guardrailTone(guardrails.stopped);
  return (
    <section className="rounded-lg border border-line bg-white p-4">
      <header className="mb-3 flex items-center justify-between">
        <h3 className="text-sm font-semibold text-ink">Guardrails &amp; Policy Check</h3>
        <StatusPill label={guardrails.summary} tone={tone} />
      </header>

      <ul className="space-y-1.5 text-xs">
        {guardrails.checks.map((check) => (
          <li key={check.rule} className="flex items-start gap-2">
            <span className={check.passed ? "text-safe" : "text-risk"}>{check.passed ? "✓" : "✗"}</span>
            <span className="text-muted">{check.message}</span>
          </li>
        ))}
      </ul>

      <div className="mt-3 border-t border-line pt-3">
        <p className="text-xs font-medium text-muted">
          DECISION: <span className={tone === "risk" ? "text-risk" : "text-safe"}>{guardrails.summary}</span>
        </p>
        {guardrails.stopped && guardrails.stop_reason && (
          <p className="mt-1 font-mono text-xs text-risk">STOP REASON: {guardrails.stop_reason}</p>
        )}
        <p className="mt-1 text-xs text-muted">
          Final action: <span className="font-mono font-medium text-ink">{actionLabel(guardrails.final_action)}</span>
          {guardrails.narrowed && (
            <span className="ml-1 text-caution">(narrowed from the AI agent's recommendation)</span>
          )}
        </p>
      </div>
    </section>
  );
}
