import type { ExplanationResponse } from "../types/agent";
import { actionLabel, formatPercent } from "../utils/format";

interface WhyExplanationPanelProps {
  explanation: ExplanationResponse;
}

export default function WhyExplanationPanel({ explanation }: WhyExplanationPanelProps) {
  return (
    <section className="rounded-lg border border-line bg-white p-4">
      <header className="mb-3">
        <h3 className="text-sm font-semibold text-ink">{explanation.headline}</h3>
      </header>

      <ul className="space-y-1.5 text-xs">
        {explanation.reasons.map((reason, i) => (
          <li
            key={i}
            className={reason.startsWith("✓") ? "text-safe" : reason.startsWith("✗") ? "text-risk" : "text-muted"}
          >
            {reason}
          </li>
        ))}
      </ul>

      {explanation.alternatives.length > 0 && (
        <div className="mt-3 border-t border-line pt-3">
          <p className="mb-1.5 text-xs font-medium text-muted">Alternative actions considered</p>
          <div className="space-y-1">
            {explanation.alternatives.map((alt) => (
              <div
                key={alt.action}
                className={`flex items-center justify-between rounded px-2 py-1 font-mono text-xs ${
                  alt.selected ? "bg-ledger-light text-ledger" : "text-muted"
                }`}
              >
                <span>{actionLabel(alt.action)}</span>
                <span className="flex items-center gap-2">
                  {alt.note ? <span className="text-[10px] italic text-muted">{alt.note}</span> : formatPercent(alt.score)}
                  {alt.selected && <span className="font-semibold">← SELECTED</span>}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
