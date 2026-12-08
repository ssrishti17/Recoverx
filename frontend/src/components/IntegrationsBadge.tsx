import { useEffect, useState } from "react";
import { getIntegrationsStatus } from "../api/client";
import type { IntegrationsStatus } from "../types/agent";
import StatusPill from "./StatusPill";

/** Shows, honestly, which parts are live (real LLM, Razorpay Test Mode) and which are simulated. */
export default function IntegrationsBadge() {
  const [status, setStatus] = useState<IntegrationsStatus | null>(null);

  useEffect(() => {
    let cancelled = false;
    getIntegrationsStatus()
      .then((s) => !cancelled && setStatus(s))
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  if (!status) return null;
  return (
    <>
      <StatusPill
        label={status.llm.live ? "LLM: live" : "LLM: offline (deterministic)"}
        tone={status.llm.live ? "safe" : "neutral"}
      />
      <StatusPill
        label={status.razorpay.configured ? "Razorpay: Test Mode" : "Razorpay: not configured"}
        tone={status.razorpay.configured ? "safe" : "neutral"}
      />
    </>
  );
}
