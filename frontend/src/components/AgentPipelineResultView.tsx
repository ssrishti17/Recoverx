/**
 * Phase 15's single-transaction result view — the AI-agent-enhanced
 * counterpart of PipelineResultView (Phase 7). Renders every stage the
 * spec's Part 8 asks for: risk, deterministic diagnosis, AI reasoning,
 * decision, guardrails/policy, simulation, "why this action", and the
 * audit timeline. Purely presentational — every value comes straight from
 * `AgentAnalyzeResponse`, nothing is recomputed here.
 */
import type { AgentAnalyzeResponse } from "../types/agent";
import PipelineRail, { type StageStatus } from "./PipelineRail";
import StatusPill from "./StatusPill";
import { formatInr, riskTone, simulationTone, guardrailTone } from "../utils/format";
import AgentReasoningPanel from "./AgentReasoningPanel";
import GuardrailChecklist from "./GuardrailChecklist";
import WhyExplanationPanel from "./WhyExplanationPanel";
import AuditTimeline from "./AuditTimeline";
import RazorpayLinkPanel from "./RazorpayLinkPanel";

interface AgentPipelineResultViewProps {
  result: AgentAnalyzeResponse;
}

export default function AgentPipelineResultView({ result }: AgentPipelineResultViewProps) {
  const { risk, diagnosis, agent, decision, guardrails, simulation, explanation, audit_timeline } = result;

  const stages: StageStatus[] = [
    {
      label: "Detect",
      detail: `${risk.risk_level} · ${formatInr(risk.revenue_at_risk)}`,
      tone: riskTone(risk.risk_level),
    },
    { label: "AI Reason", detail: agent.recommended_action, tone: "neutral" },
    { label: "Guardrails", detail: guardrails.summary, tone: guardrailTone(guardrails.stopped) },
    { label: "Simulate", detail: simulation.status, tone: simulationTone(simulation.status) },
  ];

  return (
    <div className="flex flex-col gap-4">
      <PipelineRail stages={stages} emphasizeIndex={2} />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Deterministic diagnosis — kept visually distinct from the AI's
            reasoning narrative below, per the spec's "clearly distinguish
            deterministic diagnosis / AI reasoning / policy decision". */}
        <section className="rounded-lg border border-line bg-white p-4">
          <header className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-ink">Deterministic Diagnosis</h3>
            <StatusPill label={`${Math.round(diagnosis.confidence * 100)}% confidence`} tone="neutral" />
          </header>
          <p className="font-mono text-sm font-medium text-ink">{diagnosis.root_cause}</p>
          <p className="mt-1 text-sm text-muted">{diagnosis.explanation}</p>
          {!diagnosis.eligible_for_recovery && (
            <p className="mt-3 border-t border-line pt-3 text-xs font-medium text-caution">
              Not eligible for active recovery.
            </p>
          )}
        </section>

        <AgentReasoningPanel agent={agent} />

        <GuardrailChecklist guardrails={guardrails} />

        {/* Decision & policy summary */}
        <section className="rounded-lg border border-line bg-white p-4">
          <header className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-ink">Decision Engine</h3>
            <StatusPill label={`${Math.round(decision.confidence * 100)}% confidence`} tone="neutral" />
          </header>
          <dl className="grid grid-cols-2 gap-2 font-mono text-sm">
            <dt className="text-muted">Recovery probability</dt>
            <dd className="text-right">{Math.round(decision.recovery_probability * 100)}%</dd>
            <dt className="text-muted">Expected net recovery</dt>
            <dd className="text-right font-semibold">{formatInr(decision.expected_net_recovery)}</dd>
          </dl>
          <p className="mt-3 border-t border-line pt-3 text-xs text-muted">{decision.reason}</p>
        </section>

        <WhyExplanationPanel explanation={explanation} />

        {/* Simulation */}
        <section className="rounded-lg border border-line bg-white p-4">
          <header className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-ink">Simulation</h3>
            <div className="flex items-center gap-2">
              <StatusPill label="SIMULATED" tone="neutral" />
              <StatusPill label={simulation.status} tone={simulationTone(simulation.status)} />
            </div>
          </header>
          <dl className="grid grid-cols-2 gap-2 font-mono text-sm">
            <dt className="text-muted">Action</dt>
            <dd className="text-right">{simulation.action}</dd>
            <dt className="text-muted">Recovered</dt>
            <dd className="text-right font-semibold text-safe">{formatInr(simulation.simulated_recovery_amount)}</dd>
          </dl>
          <p className="mt-3 border-t border-line pt-3 text-sm text-muted">{simulation.message}</p>
        </section>
      </div>

      <RazorpayLinkPanel result={result} />

      <AuditTimeline events={audit_timeline} />
    </div>
  );
}
