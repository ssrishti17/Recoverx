import { useState, type FormEvent } from "react";
import type { RecoveryAnalyzeRequest } from "../types/recovery";

interface TransactionFormProps {
  onSubmit: (payload: RecoveryAnalyzeRequest) => void;
  submitting: boolean;
}

const FAILURE_REASONS = [
  "temporary_bank_failure",
  "bank_unavailable",
  "expired_payment_method",
  "insufficient_funds",
  "invalid_payment_details",
  "customer_abandoned",
];

const PAYMENT_METHODS = ["card", "upi", "netbanking", "wallet"];

export default function TransactionForm({ onSubmit, submitting }: TransactionFormProps) {
  const [customerId, setCustomerId] = useState("CUST-001");
  const [transactionId, setTransactionId] = useState("TXN-001");
  const [amount, setAmount] = useState(4999);
  const [paymentMethod, setPaymentMethod] = useState(PAYMENT_METHODS[0]);
  const [status, setStatus] = useState<"failed" | "success">("failed");
  const [failureReason, setFailureReason] = useState(FAILURE_REASONS[0]);
  const [retryCount, setRetryCount] = useState(0);
  const [pastSuccesses, setPastSuccesses] = useState(7);
  const [pastFailures, setPastFailures] = useState(1);
  const [optedOut, setOptedOut] = useState(false);

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    onSubmit({
      customer: {
        customer_id: customerId,
        past_success_count: pastSuccesses,
        past_failure_count: pastFailures,
        opted_out: optedOut,
      },
      transaction: {
        transaction_id: transactionId,
        customer_id: customerId,
        amount,
        payment_method: paymentMethod,
        status,
        failure_reason: status === "failed" ? failureReason : null,
        retry_count: retryCount,
      },
    });
  }

  return (
    <form onSubmit={handleSubmit} className="grid grid-cols-1 gap-4 sm:grid-cols-2">
      <Field label="Customer ID">
        <input className={inputClass} value={customerId} onChange={(e) => setCustomerId(e.target.value)} required />
      </Field>
      <Field label="Transaction ID">
        <input className={inputClass} value={transactionId} onChange={(e) => setTransactionId(e.target.value)} required />
      </Field>
      <Field label="Amount (₹)">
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
      <Field label="Payment method">
        <select className={inputClass} value={paymentMethod} onChange={(e) => setPaymentMethod(e.target.value)}>
          {PAYMENT_METHODS.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Status">
        <select
          className={inputClass}
          value={status}
          onChange={(e) => setStatus(e.target.value as "failed" | "success")}
        >
          <option value="failed">failed</option>
          <option value="success">success</option>
        </select>
      </Field>
      {status === "failed" && (
        <Field label="Failure reason">
          <select className={inputClass} value={failureReason} onChange={(e) => setFailureReason(e.target.value)}>
            {FAILURE_REASONS.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
        </Field>
      )}
      <Field label="Retry count so far">
        <input
          type="number"
          min={0}
          className={inputClass}
          value={retryCount}
          onChange={(e) => setRetryCount(Number(e.target.value))}
        />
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
          {submitting ? "Running pipeline…" : "Run recovery pipeline"}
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
