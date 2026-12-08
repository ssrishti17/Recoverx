import { useState, type FormEvent } from "react";
import type { CheckoutAbandonmentRequest } from "../types/recovery";

interface CheckoutFormProps {
  onSubmit: (payload: CheckoutAbandonmentRequest) => void;
  submitting: boolean;
}

function minutesAgoIso(minutes: number): string {
  return new Date(Date.now() - minutes * 60_000).toISOString();
}

export default function CheckoutForm({ onSubmit, submitting }: CheckoutFormProps) {
  const [customerId, setCustomerId] = useState("CUST-001");
  const [checkoutId, setCheckoutId] = useState("CHK-001");
  const [amount, setAmount] = useState(4999);
  const [inactiveMinutes, setInactiveMinutes] = useState(60);
  const [paymentAttempted, setPaymentAttempted] = useState(false);
  const [paymentStatus, setPaymentStatus] = useState<"" | "success" | "failed">("");
  const [previousAttempts, setPreviousAttempts] = useState(0);
  const [pastSuccesses, setPastSuccesses] = useState(7);
  const [pastFailures, setPastFailures] = useState(1);
  const [optedOut, setOptedOut] = useState(false);

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const lastActivity = minutesAgoIso(inactiveMinutes);
    const started = minutesAgoIso(inactiveMinutes + 15); // started a bit before last activity

    onSubmit({
      customer: {
        customer_id: customerId,
        past_success_count: pastSuccesses,
        past_failure_count: pastFailures,
        opted_out: optedOut,
      },
      checkout: {
        checkout_id: checkoutId,
        customer_id: customerId,
        amount,
        checkout_started_at: started,
        last_activity_at: lastActivity,
        payment_attempted: paymentAttempted,
        payment_status: paymentAttempted ? (paymentStatus || "failed") : null,
        previous_recovery_attempts: previousAttempts,
      },
      reference_time: new Date().toISOString(),
    });
  }

  return (
    <form onSubmit={handleSubmit} className="grid grid-cols-1 gap-4 sm:grid-cols-2">
      <Field label="Customer ID">
        <input className={inputClass} value={customerId} onChange={(e) => setCustomerId(e.target.value)} required />
      </Field>
      <Field label="Checkout ID">
        <input className={inputClass} value={checkoutId} onChange={(e) => setCheckoutId(e.target.value)} required />
      </Field>
      <Field label="Cart amount (₹)">
        <input
          type="number"
          min={1}
          step="0.01"
          className={inputClass}
          value={amount}
          onChange={(e) => setAmount(Number(e.target.value))}
          required
        />
      </Field>
      <Field label="Minutes since last activity">
        <input
          type="number"
          min={0}
          className={inputClass}
          value={inactiveMinutes}
          onChange={(e) => setInactiveMinutes(Number(e.target.value))}
        />
        <span className="text-xs text-muted">Abandonment threshold is 30 minutes.</span>
      </Field>

      <label className="flex items-center gap-2 self-end pb-2 text-sm text-ink">
        <input
          type="checkbox"
          checked={paymentAttempted}
          onChange={(e) => setPaymentAttempted(e.target.checked)}
        />
        A payment was attempted
      </label>
      {paymentAttempted && (
        <Field label="Payment outcome">
          <select
            className={inputClass}
            value={paymentStatus}
            onChange={(e) => setPaymentStatus(e.target.value as "success" | "failed")}
          >
            <option value="success">success (completed checkout)</option>
            <option value="failed">failed (belongs to failed-payment workflow)</option>
          </select>
        </Field>
      )}

      <Field label="Previous recovery contact attempts">
        <input
          type="number"
          min={0}
          className={inputClass}
          value={previousAttempts}
          onChange={(e) => setPreviousAttempts(Number(e.target.value))}
        />
        <span className="text-xs text-muted">Policy blocks further contact at 2+.</span>
      </Field>
      <Field label="Customer past successes">
        <input
          type="number"
          min={0}
          className={inputClass}
          value={pastSuccesses}
          onChange={(e) => setPastSuccesses(Number(e.target.value))}
        />
      </Field>
      <Field label="Customer past failures">
        <input
          type="number"
          min={0}
          className={inputClass}
          value={pastFailures}
          onChange={(e) => setPastFailures(Number(e.target.value))}
        />
      </Field>
      <label className="flex items-center gap-2 self-end pb-2 text-sm text-ink">
        <input type="checkbox" checked={optedOut} onChange={(e) => setOptedOut(e.target.checked)} />
        Customer has opted out of contact
      </label>

      <div className="sm:col-span-2">
        <button
          type="submit"
          disabled={submitting}
          className="rounded-md bg-ledger px-4 py-2 text-sm font-medium text-white transition hover:bg-ledger/90 disabled:opacity-50"
        >
          {submitting ? "Running pipeline…" : "Analyze checkout"}
        </button>
      </div>
    </form>
  );
}

const inputClass =
  "w-full rounded-md border border-line bg-white px-3 py-2 text-sm text-ink font-mono focus:border-ledger";

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-xs font-medium text-muted">{label}</span>
      {children}
    </label>
  );
}
