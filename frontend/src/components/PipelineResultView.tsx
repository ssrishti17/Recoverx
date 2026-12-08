import type {
  RiskAssessmentResponse,
  DiagnosisResultResponse,
  DecisionResultResponse,
  PolicyDecisionResponse,
  SimulationResultResponse,
} from "../types/recovery";
import PipelineRail, { type StageStatus } from "./PipelineRail";
import StatusPill from "./StatusPill";
import { formatInr, riskTone, policyTone, simulationTone } from "../utils/format";

interface PipelineResultViewProps {
  risk: RiskAssessmentResponse;
  diagnosis: DiagnosisResultResponse;
  decision: DecisionResultResponse;
  policy: PolicyDecisionResponse;
  simulation: SimulationResultResponse;
}

export default function PipelineResultView({
  risk,
  diagnosis,
  decision,
  policy,
  simulation,
}: PipelineResultViewProps) {
  const stages: StageStatus[] = [
    { label: "Detect", detail: `${risk.risk_level} · ${formatInr(risk.revenue_at_risk)}`, tone: riskTone(risk.risk_level) },
    { label: "Diagnose", detail: diagnosis.root_cause, tone: "neutral" },
    { label: "Decide", detail: decision.recommended_action, tone: "neutral" },
    { label: "Policy", detail: policy.decision, tone: policyTone(policy.decision) },
    { label: "Simulate", detail: simulation.status, tone: simulationTone(simulation.status) },
  ];

  return (
    <div className="flex flex-col gap-4">
      <PipelineRail stages={stages} emphasizeIndex={3} />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Risk */}
        <section className="rounded-lg border border-line bg-white p-4">
          <header className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-ink">Revenue Risk</h3>
            <StatusPill label={risk.risk_level} tone={riskTone(risk.risk_level)} />
          </header>
          <dl className="grid grid-cols-2 gap-2 font-mono text-sm">
            <dt className="text-muted">Risk score</dt>
            <dd className="text-right">{risk.risk_score}/100</dd>
            <dt className="text-muted">Revenue at risk</dt>
            <dd className="text-right">{formatInr(risk.revenue_at_risk)}</dd>
          </dl>
          <ul className="mt-3 space-y-1 border-t border-line pt-3 text-xs text-muted">
            {risk.reasons.map((reason, i) => (
              <li key={i}>· {reason}</li>
            ))}
          </ul>
        </section>

        {/* Diagnosis */}
        <section className="rounded-lg border border-line bg-white p-4">
          <header className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-ink">Diagnosis</h3>
            <StatusPill label={`${Math.round(diagnosis.confidence * 100)}% confidence`} tone="neutral" />
          </header>
          <p className="font-mono text-sm font-medium text-ink">{diagnosis.root_cause}</p>
          <p className="mt-1 text-sm text-muted">{diagnosis.explanation}</p>
          <ul className="mt-3 space-y-1 border-t border-line pt-3 text-xs text-muted">
            {diagnosis.evidence.map((e, i) => (
              <li key={i} className="font-mono">
                · {e}
              </li>
            ))}
          </ul>
          {!diagnosis.eligible_for_recovery && (
            <p className="mt-3 text-xs font-medium text-caution">Not eligible for active recovery.</p>
          )}
        </section>

        {/* Decision */}
        <section className="rounded-lg border border-line bg-white p-4">
          <header className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-ink">Decision</h3>
            <StatusPill label={`${Math.round(decision.confidence * 100)}% confidence`} tone="neutral" />
          </header>
          <p className="font-mono text-sm font-medium text-ledger">{decision.recommended_action}</p>
          <dl className="mt-2 grid grid-cols-2 gap-2 font-mono text-sm">
            <dt className="text-muted">Recovery probability</dt>
            <dd className="text-right">{Math.round(decision.recovery_probability * 100)}%</dd>
            <dt className="text-muted">Expected recovery</dt>
            <dd className="text-right">{formatInr(decision.expected_recovery)}</dd>
            <dt className="text-muted">Intervention cost</dt>
            <dd className="text-right">{formatInr(decision.intervention_cost)}</dd>
            <dt className="text-muted">Expected net recovery</dt>
            <dd className="text-right font-semibold">{formatInr(decision.expected_net_recovery)}</dd>
          </dl>
          <p className="mt-3 border-t border-line pt-3 text-xs text-muted">{decision.reason}</p>
          {decision.alternatives.length > 0 && (
            <div className="mt-3 space-y-1">
              <p className="text-xs font-medium text-muted">Alternatives considered</p>
              {decision.alternatives.map((alt) => (
                <div key={alt.action} className="flex justify-between font-mono text-xs text-muted">
                  <span>{alt.action}</span>
                  <span>{formatInr(alt.expected_net_recovery)} net</span>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Policy */}
        <section className="rounded-lg border border-line bg-white p-4">
          <header className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-ink">Policy</h3>
            <StatusPill label={policy.decision} tone={policyTone(policy.decision)} />
          </header>
          <dl className="grid grid-cols-2 gap-2 font-mono text-sm">
            <dt className="text-muted">Requested</dt>
            <dd className="text-right">{policy.requested_action}</dd>
            <dt className="text-muted">Final action</dt>
            <dd className="text-right font-semibold">{policy.final_action}</dd>
            <dt className="text-muted">Allowed</dt>
            <dd className="text-right">{policy.allowed ? "yes" : "no"}</dd>
          </dl>
          {policy.blocked_rules.length > 0 && (
            <p className="mt-2 font-mono text-xs text-risk">
              Blocked by: {policy.blocked_rules.join(", ")}
            </p>
          )}
          <ul className="mt-3 space-y-1 border-t border-line pt-3 text-xs text-muted">
            {policy.policy_reasons.map((reason, i) => (
              <li key={i}>· {reason}</li>
            ))}
          </ul>
        </section>

        {/* Simulation */}
        <section className="rounded-lg border border-line bg-white p-4 lg:col-span-2">
          <header className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-ink">Simulation</h3>
            <div className="flex items-center gap-2">
              <StatusPill label="SIMULATED — no real action taken" tone="neutral" />
              <StatusPill label={simulation.status} tone={simulationTone(simulation.status)} />
            </div>
          </header>
          <dl className="grid grid-cols-2 gap-2 font-mono text-sm sm:grid-cols-4">
            <dt className="text-muted">Action</dt>
            <dd className="text-right sm:text-left">{simulation.action}</dd>
            <dt className="text-muted">Simulated recovery</dt>
            <dd className="text-right sm:text-left">{formatInr(simulation.simulated_recovery_amount)}</dd>
            <dt className="text-muted">Simulated cost</dt>
            <dd className="text-right sm:text-left">{formatInr(simulation.simulated_cost)}</dd>
            <dt className="text-muted">Simulation ID</dt>
            <dd className="truncate text-right sm:text-left" title={simulation.simulation_id}>
              {simulation.simulation_id}
            </dd>
          </dl>
          <p className="mt-3 border-t border-line pt-3 text-sm text-muted">{simulation.message}</p>
        </section>
      </div>
    </div>
  );
}
