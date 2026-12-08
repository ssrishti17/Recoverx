import { useEffect, useState } from "react";
import { getAgentEvaluationReport } from "../api/client";
import type { AgentEvaluationReportResponse } from "../types/agent";
import { formatInr, formatPercent } from "../utils/format";

type LoadState = "loading" | "error" | "success";

export default function MoneyRecoveredDashboard() {
  const [state, setState] = useState<LoadState>("loading");
  const [report, setReport] = useState<AgentEvaluationReportResponse | null>(null);
  const [n, setN] = useState(5000);

  useEffect(() => {
    let cancelled = false;
    setState("loading");
    getAgentEvaluationReport(n)
      .then((r) => {
        if (!cancelled) {
          setReport(r);
          setState("success");
        }
      })
      .catch(() => {
        if (!cancelled) setState("error");
      });
    return () => {
      cancelled = true;
    };
  }, [n]);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-ink">RecoverX Performance</h2>
          <p className="text-xs text-muted">
            Batch evaluation over synthetic transactions — every number below comes from actually running the
            Phase 15 pipeline, not an estimate.
          </p>
        </div>
        <label className="flex items-center gap-2 text-xs text-muted">
          Cases evaluated
          <select
            className="rounded-md border border-line bg-white px-2 py-1 font-mono text-xs"
            value={n}
            onChange={(e) => setN(Number(e.target.value))}
          >
            {[500, 1000, 2500, 5000].map((option) => (
              <option key={option} value={option}>
                {option.toLocaleString("en-IN")}
              </option>
            ))}
          </select>
        </label>
      </div>

      {state === "loading" && (
        <div className="rounded-lg border border-line bg-white p-8 text-center text-sm text-muted" role="status">
          Running batch evaluation…
        </div>
      )}

      {state === "error" && (
        <div className="rounded-lg border border-risk bg-risk-light p-4 text-sm text-risk" role="alert">
          Could not load the evaluation report. Check that the backend is running.
        </div>
      )}

      {state === "success" && report && (
        <>
          {/* The headline business metric — deliberately the largest, most
              visually dominant element on this page. Risk score is never
              given this treatment anywhere in the app. */}
          <div className="rounded-lg border border-safe bg-safe-light p-6 text-center">
            <p className="text-xs font-medium uppercase tracking-wide text-safe">₹ Revenue Recovered</p>
            <p className="mt-1 font-mono text-4xl font-bold text-safe sm:text-5xl">
              {formatInr(report.revenue_recovered)}
            </p>
            <p className="mt-1 text-xs text-safe/80">
              {formatPercent(report.revenue_recovery_percentage)} of {formatInr(report.total_revenue_at_risk)} at
              risk, across {report.total_cases.toLocaleString("en-IN")} cases
            </p>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Metric label="Cases evaluated" value={report.total_cases.toLocaleString("en-IN")} />
            <Metric label="Revenue at risk" value={formatInr(report.total_revenue_at_risk)} />
            <Metric label="Eligible cases" value={report.eligible_cases.toLocaleString("en-IN")} />
            <Metric label="Recovery attempts" value={report.recovery_attempts.toLocaleString("en-IN")} />
            <Metric label="Successful recoveries" value={report.successful_recoveries.toLocaleString("en-IN")} />
            <Metric
              label="Recovery rate"
              value={report.recovery_rate !== null ? formatPercent(report.recovery_rate) : "n/a"}
            />
            <Metric label="Blocked actions" value={report.blocked_actions.toLocaleString("en-IN")} />
            <Metric label="Customer opt-outs" value={report.customer_opt_outs.toLocaleString("en-IN")} />
            <Metric label="Stopped cases" value={report.stopped_cases.toLocaleString("en-IN")} />
            <Metric label="Average recovery value" value={formatInr(report.average_recovery_value)} />
          </div>

          <p className="text-[11px] text-muted">
            Precision/Recall/F1/ROC-AUC are deliberately not shown: this dataset has no fabricated ground-truth
            "should have recovered" label to grade against (see Phase 13's dataset generator), and inventing one
            would violate this project's own anti-hallucination principle. Every metric above is a real, directly
            observed count or sum instead.
          </p>
        </>
      )}
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-line bg-white p-3">
      <p className="text-[11px] text-muted">{label}</p>
      <p className="mt-1 font-mono text-lg font-semibold text-ink">{value}</p>
    </div>
  );
}
