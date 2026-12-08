import type { AuditEventResponse } from "../types/agent";

interface AuditTimelineProps {
  events: AuditEventResponse[];
}

const STAGE_LABELS: Record<string, string> = {
  DETECT: "Detect",
  RISK_ASSESSED: "Risk",
  AI_DIAGNOSIS: "AI Diagnosis",
  DECISION: "Decision",
  POLICY: "Policy",
  GUARDRAIL_CHECK: "Guardrails",
  ACTION: "Action",
  VERIFY: "Verify",
  MEASURE: "Measure",
  PIPELINE: "Pipeline",
  AUDIT: "Audit",
};

function isNegative(event: AuditEventResponse): boolean {
  return event.new_state === "STOPPED" || event.new_state === "UNRECOVERED";
}

export default function AuditTimeline({ events }: AuditTimelineProps) {
  return (
    <section className="rounded-lg border border-line bg-white p-4">
      <header className="mb-3">
        <h3 className="text-sm font-semibold text-ink">Agent Activity / Audit Timeline</h3>
      </header>

      <ol className="space-y-0">
        {events.map((event, i) => (
          <li key={i} className="relative flex gap-3 pb-4 last:pb-0">
            {i < events.length - 1 && (
              <span className="absolute left-[5px] top-3 h-full w-px bg-line" aria-hidden="true" />
            )}
            <span
              className={`relative mt-1.5 h-[10px] w-[10px] shrink-0 rounded-full ${
                isNegative(event) ? "bg-risk" : "bg-safe"
              }`}
              aria-hidden="true"
            />
            <div className="flex-1">
              <div className="flex flex-wrap items-baseline justify-between gap-x-2">
                <span className="text-xs font-semibold uppercase tracking-wide text-ink">
                  {STAGE_LABELS[event.event_type] ?? event.event_type}
                </span>
                <span className="font-mono text-[10px] text-muted">
                  {new Date(event.created_at).toLocaleTimeString()}
                </span>
              </div>
              <p className="mt-0.5 text-xs text-muted">{event.reason}</p>
              {Object.keys(event.metadata).length > 0 && (
                <details className="mt-1">
                  <summary className="cursor-pointer text-[10px] text-muted/70">metadata</summary>
                  <pre className="mt-1 overflow-x-auto rounded bg-paper p-2 font-mono text-[10px] text-muted">
                    {JSON.stringify(event.metadata, null, 2)}
                  </pre>
                </details>
              )}
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}
