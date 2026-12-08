/**
 * Thin fetch wrapper around the RecoverX API. Contains no business logic —
 * it only calls the backend and returns typed JSON. Every judgment (risk,
 * diagnosis, decision, policy, simulation) happens server-side, exactly as
 * the architecture requires; this file must never recompute any of it.
 */
import type {
  RecoveryAnalyzeRequest,
  RecoveryAnalyzeResponse,
  CheckoutAbandonmentRequest,
  CheckoutAbandonmentResponse,
  HealthResponse,
  ApiError,
} from "../types/recovery";
import type {
  AgentAnalyzeRequest,
  AgentAnalyzeResponse,
  MerchantPolicyResponse,
  AgentEvaluationReportResponse,
  IntegrationsStatus,
  PaymentLinkRecord,
} from "../types/agent";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";

export class ApiRequestError extends Error {
  constructor(
    message: string,
    public status: number,
    public detail: ApiError["detail"]
  ) {
    super(message);
    this.name = "ApiRequestError";
  }
}

async function request<TResponse>(path: string, options?: RequestInit): Promise<TResponse> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options?.headers ?? {}) },
  });

  if (!response.ok) {
    let detail: ApiError["detail"] = `Request failed with status ${response.status}`;
    try {
      const body = (await response.json()) as ApiError;
      detail = body.detail ?? detail;
    } catch {
      // response body wasn't JSON — keep the generic detail above
    }
    throw new ApiRequestError(
      typeof detail === "string" ? detail : "Validation failed — see field errors below.",
      response.status,
      detail
    );
  }

  return (await response.json()) as TResponse;
}

export function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>("/api/v1/health");
}

export function analyzeRecovery(
  payload: RecoveryAnalyzeRequest
): Promise<RecoveryAnalyzeResponse> {
  return request<RecoveryAnalyzeResponse>("/api/v1/recovery/analyze", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function analyzeCheckoutAbandonment(
  payload: CheckoutAbandonmentRequest
): Promise<CheckoutAbandonmentResponse> {
  return request<CheckoutAbandonmentResponse>(
    "/api/v1/recovery/checkout-abandonment/analyze",
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

// --- Phase 15: AI Agent additions. Purely additive — nothing above this
// line is called by, or needs to know about, anything below it. ---

export function analyzeWithAgent(payload: AgentAnalyzeRequest): Promise<AgentAnalyzeResponse> {
  return request<AgentAnalyzeResponse>("/api/v1/agent/analyze", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getMerchantPolicyConfig(): Promise<MerchantPolicyResponse> {
  return request<MerchantPolicyResponse>("/api/v1/agent/policy/config");
}

export function getAgentEvaluationReport(n = 5000, seed?: number): Promise<AgentEvaluationReportResponse> {
  const params = new URLSearchParams({ n: String(n) });
  if (seed !== undefined) params.set("seed", String(seed));
  return request<AgentEvaluationReportResponse>(`/api/v1/agent/evaluation/report?${params.toString()}`);
}

// --- Razorpay Test Mode + integrations status (additive) ---

export function getIntegrationsStatus(): Promise<IntegrationsStatus> {
  return request<IntegrationsStatus>("/api/v1/integrations/status");
}

export function createPaymentLink(transactionId: string): Promise<PaymentLinkRecord> {
  return request<PaymentLinkRecord>(
    `/api/v1/recovery/${encodeURIComponent(transactionId)}/payment-link`,
    { method: "POST" }
  );
}

export function getPaymentLink(transactionId: string): Promise<PaymentLinkRecord> {
  return request<PaymentLinkRecord>(`/api/v1/recovery/${encodeURIComponent(transactionId)}/payment-link`);
}
