import type { AgentResultResponse } from "../types/agent";
import StatusPill from "./StatusPill";
import { actionLabel, formatPercent } from "../utils/format";

interface AgentReasoningPanelProps {
  agent: AgentResultResponse;
}

export default function AgentReasoningPanel({ agent }: AgentReasoningPanelProps) {
  return (
    <section className="rounded-lg border border-line bg-white p-4">
      <header className="mb-3 flex items-center justify-between">
        <h3 className="text-sm font-semibold text-ink">AI Diagnosis &amp; Reasoning</h3>
        <StatusPill label={`${formatPercent(agent.confidence)} confidence`} tone="neutral" />
      </header>

      <p className="font-mono text-sm font-medium text-ink">{agent.diagnosis}</p>
      <p className="mt-2 text-sm text-muted">{agent.reasoning}</p>

      <div className="mt-3 border-t border-line pt-3">
        <p className="text-xs font-medium text-muted">Recommended action</p>
        <p className="font-mono text-sm font-semibold text-ledger">{actionLabel(agent.recommended_action)}</p>
      </div>

      <details className="mt-3 border-t border-line pt-3">
        <summary className="cursor-pointer text-xs font-medium text-muted">
          Evidence ({agent.evidence.length})
        </summary>
        <ul className="mt-2 space-y-1 text-xs text-muted">
          {agent.evidence.map((e, i) => (
            <li key={i} className="font-mono">
              · {e}
            </li>
          ))}
        </ul>
      </details>

      {agent.alternative_actions.length > 0 && (
        <details className="mt-3 border-t border-line pt-3">
          <summary className="cursor-pointer text-xs font-medium text-muted">
            Alternative actions considered ({agent.alternative_actions.length})
          </summary>
          <div className="mt-2 space-y-1">
            {agent.alternative_actions.map((alt) => (
              <div key={alt.action} className="flex justify-between font-mono text-xs text-muted">
                <span>{actionLabel(alt.action)}</span>
                <span>{formatPercent(alt.score)}</span>
              </div>
            ))}
          </div>
        </details>
      )}

      <p className="mt-3 border-t border-line pt-3 text-[11px] text-muted">
        Provider: <span className="font-mono">{agent.provider}</span> — deterministic, offline, no external API
        call.
      </p>
    </section>
  );
}
