/**
 * Offers a real Razorpay Test Mode Payment Link, but ONLY when the backend's
 * deterministic Policy + Guardrail layers already allowed a SEND_PAYMENT_LINK
 * action. The button never decides anything — the server re-checks every rule
 * and refuses otherwise. Nothing here moves real money (Test Mode keys only).
 */
import { useState } from "react";
import { createPaymentLink, getPaymentLink, ApiRequestError } from "../api/client";
import type { PaymentLinkRecord } from "../types/agent";
import type { AgentAnalyzeResponse } from "../types/agent";
import StatusPill from "./StatusPill";

export default function RazorpayLinkPanel({ result }: { result: AgentAnalyzeResponse }) {
  const [link, setLink] = useState<PaymentLinkRecord | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const { guardrails, policy } = result;
  const eligible =
    guardrails.allowed && guardrails.final_action === "SEND_PAYMENT_LINK" && !policy.escalation_required;
  if (!eligible) return null;

  const run = async (fn: () => Promise<PaymentLinkRecord>) => {
    setBusy(true);
    setError(null);
    try {
      setLink(await fn());
    } catch (e) {
      setError(e instanceof ApiRequestError ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="rounded-lg border border-line bg-white p-4">
      <header className="mb-3 flex items-center justify-between">
        <h3 className="text-sm font-semibold text-ink">Razorpay Payment Link</h3>
        <StatusPill label="TEST MODE" tone="caution" />
      </header>
      {!link ? (
        <>
          <p className="text-sm text-muted">
            Policy and guardrails allowed a payment link. The simulation above is the offline estimate; this
            button creates a real Razorpay Test Mode link for the same case.
          </p>
          <button
            type="button"
            disabled={busy}
            onClick={() => run(() => createPaymentLink(result.transaction_id))}
            className="mt-3 rounded-md bg-ink px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
          >
            {busy ? "Creating…" : "Create Test Mode link"}
          </button>
        </>
      ) : (
        <div className="space-y-2 font-mono text-sm">
          <a href={link.short_url} target="_blank" rel="noreferrer" className="break-all text-safe underline">
            {link.short_url}
          </a>
          <div className="flex items-center gap-2">
            <StatusPill label={link.status.toUpperCase()} tone={link.status === "paid" ? "safe" : "neutral"} />
            <button
              type="button"
              disabled={busy}
              onClick={() => run(() => getPaymentLink(result.transaction_id))}
              className="text-xs text-muted underline disabled:opacity-50"
            >
              Refresh status
            </button>
          </div>
          <p className="text-xs text-muted">
            Status turns PAID when Razorpay's signed webhook confirms the payment.
          </p>
        </div>
      )}
      {error && <p className="mt-3 text-sm text-risk">{error}</p>}
    </section>
  );
}
