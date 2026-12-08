import type { AbandonmentAssessmentResponse } from "../types/recovery";
import StatusPill from "./StatusPill";
import { formatInr } from "../utils/format";

export default function AbandonmentSummary({
  abandonment,
}: {
  abandonment: AbandonmentAssessmentResponse;
}) {
  return (
    <section className="rounded-lg border border-line bg-white p-4">
      <header className="mb-3 flex items-center justify-between">
        <h3 className="text-sm font-semibold text-ink">Abandonment Assessment</h3>
        <StatusPill
          label={abandonment.is_abandoned ? "ABANDONED" : "NOT AN OPPORTUNITY"}
          tone={abandonment.is_abandoned ? "caution" : "safe"}
        />
      </header>
      <p className="text-sm text-muted">{abandonment.explanation}</p>
      <dl className="mt-3 grid grid-cols-2 gap-2 border-t border-line pt-3 font-mono text-sm">
        <dt className="text-muted">Inactive for</dt>
        <dd className="text-right">{abandonment.abandonment_age_minutes.toFixed(1)} min</dd>
        <dt className="text-muted">Amount at risk</dt>
        <dd className="text-right">{formatInr(abandonment.amount_at_risk)}</dd>
      </dl>
      <ul className="mt-3 space-y-1 border-t border-line pt-3 text-xs text-muted">
        {abandonment.evidence.map((e, i) => (
          <li key={i} className="font-mono">
            · {e}
          </li>
        ))}
      </ul>
      {!abandonment.is_abandoned && (
        <p className="mt-3 text-xs text-muted">
          No pipeline was run — there is nothing to recover, so Risk/Diagnosis/Decision/
          Policy/Simulation are skipped entirely for this checkout.
        </p>
      )}
    </section>
  );
}
