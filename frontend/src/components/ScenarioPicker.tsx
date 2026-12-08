import type { AgentAnalyzeRequest } from "../types/agent";

interface Scenario {
  key: string;
  label: string;
  description: string;
  payload: AgentAnalyzeRequest;
}

const SCENARIOS: Scenario[] = [
  {
    key: "A",
    label: "A · Successful recovery",
    description: "Temporary failure, strong payment history → high-value retry recommended and allowed.",
    payload: {
      customer: { customer_id: "CUST-DEMO-A", past_success_count: 8, past_failure_count: 1, opted_out: false },
      transaction: {
        transaction_id: "TXN-DEMO-A", customer_id: "CUST-DEMO-A", amount: 45000, payment_method: "card",
        status: "failed", failure_reason: "temporary_bank_failure", retry_count: 0,
      },
    },
  },
  {
    key: "B",
    label: "B · Customer opted out",
    description: "Customer has opted out of contact → guardrails stop any contact action, regardless of value.",
    payload: {
      customer: { customer_id: "CUST-DEMO-B", past_success_count: 5, past_failure_count: 1, opted_out: true },
      transaction: {
        transaction_id: "TXN-DEMO-B", customer_id: "CUST-DEMO-B", amount: 2500, payment_method: "upi",
        status: "failed", failure_reason: "expired_payment_method", retry_count: 0,
      },
    },
  },
  {
    key: "C",
    label: "C · Retry / contact limit reached",
    description: "Customer already contacted at the policy limit → further automated contact is blocked.",
    payload: {
      customer: { customer_id: "CUST-DEMO-C", past_success_count: 2, past_failure_count: 1, opted_out: false },
      transaction: {
        transaction_id: "TXN-DEMO-C", customer_id: "CUST-DEMO-C", amount: 1500, payment_method: "card",
        status: "failed", failure_reason: "temporary_bank_failure", retry_count: 3,
      },
    },
  },
  {
    key: "D",
    label: "D · Permanent failure",
    description: "Invalid payment details → no aggressive retry; a safe alternative action is chosen instead.",
    payload: {
      customer: { customer_id: "CUST-DEMO-D", past_success_count: 3, past_failure_count: 0, opted_out: false },
      transaction: {
        transaction_id: "TXN-DEMO-D", customer_id: "CUST-DEMO-D", amount: 800, payment_method: "card",
        status: "failed", failure_reason: "invalid_payment_details", retry_count: 0,
      },
    },
  },
  {
    key: "E",
    label: "E · Expired card → Razorpay link",
    description: "Expired card, good history → a payment link is allowed; create a real Razorpay Test Mode link.",
    payload: {
      customer: { customer_id: "CUST-DEMO-E", past_success_count: 6, past_failure_count: 1, opted_out: false },
      transaction: {
        transaction_id: "TXN-DEMO-E", customer_id: "CUST-DEMO-E", amount: 4999, payment_method: "card",
        status: "failed", failure_reason: "expired_payment_method", retry_count: 0,
      },
    },
  },
];

interface ScenarioPickerProps {
  onRun: (payload: AgentAnalyzeRequest) => void;
  disabled: boolean;
}

export default function ScenarioPicker({ onRun, disabled }: ScenarioPickerProps) {
  return (
    <div className="rounded-lg border border-line bg-white p-4">
      <p className="mb-3 text-xs font-medium text-muted">Try a demo scenario</p>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {SCENARIOS.map((scenario) => (
          <button
            key={scenario.key}
            type="button"
            disabled={disabled}
            onClick={() => onRun(scenario.payload)}
            className="rounded-md border border-line px-3 py-2 text-left text-xs transition hover:border-ledger hover:bg-ledger-light disabled:opacity-50"
          >
            <span className="block font-medium text-ink">{scenario.label}</span>
            <span className="mt-0.5 block text-muted">{scenario.description}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
