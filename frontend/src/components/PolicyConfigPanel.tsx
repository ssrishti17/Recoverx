import { useEffect, useState } from "react";
import { getMerchantPolicyConfig } from "../api/client";
import type { MerchantPolicyResponse } from "../types/agent";
import { actionLabel, formatPercent } from "../utils/format";

export default function PolicyConfigPanel() {
  const [config, setConfig] = useState<MerchantPolicyResponse | null>(null);

  useEffect(() => {
    let cancelled = false;
    getMerchantPolicyConfig()
      .then((c) => {
        if (!cancelled) setConfig(c);
      })
      .catch(() => {
        /* silently omit — this panel is informational only */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (!config) return null;

  return (
    <details className="rounded-lg border border-line bg-white p-4">
      <summary className="cursor-pointer text-sm font-semibold text-ink">Merchant Recovery Policy (current)</summary>
      <dl className="mt-3 grid grid-cols-1 gap-2 font-mono text-xs sm:grid-cols-2">
        <dt className="text-muted">Max retries</dt>
        <dd>{config.max_retries}</dd>
        <dt className="text-muted">Min recovery probability</dt>
        <dd>{formatPercent(config.min_recovery_probability)}</dd>
        <dt className="text-muted">Min expected recovery value</dt>
        <dd>₹{config.min_expected_recovery_value.toLocaleString("en-IN")}</dd>
        <dt className="text-muted">Customer opt-out protection</dt>
        <dd>{config.customer_opt_out_protection ? "enabled" : "disabled"}</dd>
        <dt className="text-muted">Automatic action</dt>
        <dd>{config.automatic_action_enabled ? "enabled" : "disabled"}</dd>
      </dl>
      <div className="mt-2 border-t border-line pt-2">
        <p className="text-[11px] text-muted">Allowed actions</p>
        <p className="mt-1 text-xs text-ink">{config.allowed_actions.map(actionLabel).join(", ")}</p>
      </div>
    </details>
  );
}
