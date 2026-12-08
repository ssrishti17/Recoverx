import { useState } from "react";
import HealthIndicator from "./components/HealthIndicator";
import IntegrationsBadge from "./components/IntegrationsBadge";
import TransactionForm from "./components/TransactionForm";
import CheckoutForm from "./components/CheckoutForm";
import PipelineResultView from "./components/PipelineResultView";
import AbandonmentSummary from "./components/AbandonmentSummary";
import ErrorPanel from "./components/ErrorPanel";
import Hero from "./components/Hero";
import ScenarioPicker from "./components/ScenarioPicker";
import AgentPipelineResultView from "./components/AgentPipelineResultView";
import MoneyRecoveredDashboard from "./components/MoneyRecoveredDashboard";
import PolicyConfigPanel from "./components/PolicyConfigPanel";
import {
  analyzeRecovery,
  analyzeCheckoutAbandonment,
  analyzeWithAgent,
  ApiRequestError,
} from "./api/client";
import type { RecoveryAnalyzeResponse, CheckoutAbandonmentResponse } from "./types/recovery";
import type { AgentAnalyzeRequest, AgentAnalyzeResponse } from "./types/agent";

type Workflow = "failed-payment" | "checkout-abandonment" | "ai-agent";
type LoadState = "idle" | "loading" | "error" | "success";

export default function App() {
  const [workflow, setWorkflow] = useState<Workflow>("ai-agent");
  const [loadState, setLoadState] = useState<LoadState>("idle");
  const [error, setError] = useState<ApiRequestError | Error | null>(null);
  const [recoveryResult, setRecoveryResult] = useState<RecoveryAnalyzeResponse | null>(null);
  const [checkoutResult, setCheckoutResult] = useState<CheckoutAbandonmentResponse | null>(null);
  const [agentResult, setAgentResult] = useState<AgentAnalyzeResponse | null>(null);

  function switchWorkflow(next: Workflow) {
    setWorkflow(next);
    setLoadState("idle");
    setError(null);
  }

  async function handleTransactionSubmit(
    payload: Parameters<typeof analyzeRecovery>[0]
  ) {
    setLoadState("loading");
    setError(null);
    try {
      const result = await analyzeRecovery(payload);
      setRecoveryResult(result);
      setLoadState("success");
    } catch (err) {
      setError(err instanceof Error ? err : new Error("Unknown error"));
      setLoadState("error");
    }
  }

  async function handleCheckoutSubmit(
    payload: Parameters<typeof analyzeCheckoutAbandonment>[0]
  ) {
    setLoadState("loading");
    setError(null);
    try {
      const result = await analyzeCheckoutAbandonment(payload);
      setCheckoutResult(result);
      setLoadState("success");
    } catch (err) {
      setError(err instanceof Error ? err : new Error("Unknown error"));
      setLoadState("error");
    }
  }

  async function handleAgentSubmit(payload: AgentAnalyzeRequest) {
    setLoadState("loading");
    setError(null);
    try {
      const result = await analyzeWithAgent(payload);
      setAgentResult(result);
      setLoadState("success");
    } catch (err) {
      setError(err instanceof Error ? err : new Error("Unknown error"));
      setLoadState("error");
    }
  }

  return (
    <div className="min-h-screen bg-paper">
      <header className="border-b border-line bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-4">
          <div>
            <h1 className="text-lg font-semibold text-ink">RecoverX</h1>
            <p className="text-xs text-muted">
              AI revenue recovery pipeline · every action shown below is <span className="font-mono">SIMULATED</span>
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-end gap-2">
            <HealthIndicator />
            <IntegrationsBadge />
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-6 py-8">
        <div className="mb-6">
          <Hero />
        </div>

        <div className="mb-6 flex gap-2 border-b border-line">
          <TabButton active={workflow === "ai-agent"} onClick={() => switchWorkflow("ai-agent")}>
            AI Agent (Phase 15)
          </TabButton>
          <TabButton
            active={workflow === "failed-payment"}
            onClick={() => switchWorkflow("failed-payment")}
          >
            Failed Payment Recovery
          </TabButton>
          <TabButton
            active={workflow === "checkout-abandonment"}
            onClick={() => switchWorkflow("checkout-abandonment")}
          >
            Checkout Abandonment Recovery
          </TabButton>
        </div>

        {workflow === "ai-agent" && (
          <div className="mb-6">
            <ScenarioPicker onRun={handleAgentSubmit} disabled={loadState === "loading"} />
          </div>
        )}

        <section className="rounded-lg border border-line bg-white p-6">
          {workflow === "failed-payment" && (
            <TransactionForm onSubmit={handleTransactionSubmit} submitting={loadState === "loading"} />
          )}
          {workflow === "checkout-abandonment" && (
            <CheckoutForm onSubmit={handleCheckoutSubmit} submitting={loadState === "loading"} />
          )}
          {workflow === "ai-agent" && (
            <TransactionForm onSubmit={handleAgentSubmit} submitting={loadState === "loading"} />
          )}
        </section>

        <div className="mt-6">
          {loadState === "loading" && (
            <p className="text-sm text-muted" role="status">
              Running pipeline…
            </p>
          )}

          {loadState === "error" && error && <ErrorPanel error={error} />}

          {loadState === "success" && workflow === "failed-payment" && recoveryResult && (
            <PipelineResultView
              risk={recoveryResult.risk}
              diagnosis={recoveryResult.diagnosis}
              decision={recoveryResult.decision}
              policy={recoveryResult.policy}
              simulation={recoveryResult.simulation}
            />
          )}

          {loadState === "success" && workflow === "checkout-abandonment" && checkoutResult && (
            <div className="flex flex-col gap-4">
              <AbandonmentSummary abandonment={checkoutResult.abandonment} />
              {checkoutResult.risk &&
                checkoutResult.diagnosis &&
                checkoutResult.decision &&
                checkoutResult.policy &&
                checkoutResult.simulation && (
                  <PipelineResultView
                    risk={checkoutResult.risk}
                    diagnosis={checkoutResult.diagnosis}
                    decision={checkoutResult.decision}
                    policy={checkoutResult.policy}
                    simulation={checkoutResult.simulation}
                  />
                )}
            </div>
          )}

          {loadState === "success" && workflow === "ai-agent" && agentResult && (
            <AgentPipelineResultView result={agentResult} />
          )}
        </div>

        {workflow === "ai-agent" && (
          <div className="mt-10 flex flex-col gap-6 border-t border-line pt-8">
            <MoneyRecoveredDashboard />
            <PolicyConfigPanel />
          </div>
        )}
      </main>
    </div>
  );
}

function TabButton({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium transition ${
        active ? "border-ledger text-ledger" : "border-transparent text-muted hover:text-ink"
      }`}
    >
      {children}
    </button>
  );
}
