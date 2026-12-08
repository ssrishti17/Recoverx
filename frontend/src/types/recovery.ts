/**
 * Types mirror recoverx/api/schemas/recovery.py field-for-field. If the
 * backend schema changes, this file is the one place to update on the
 * frontend — nothing else should redeclare these shapes.
 */

// --- Failed-payment workflow request ---

export interface CustomerRequest {
  customer_id: string;
  segment?: string;
  past_success_count?: number;
  past_failure_count?: number;
  opted_out?: boolean;
}

export interface TransactionRequest {
  transaction_id: string;
  customer_id: string;
  amount: number;
  currency?: string;
  payment_method: string;
  status: string;
  failure_reason?: string | null;
  retry_count?: number;
}

export interface RecoveryAnalyzeRequest {
  customer: CustomerRequest;
  transaction: TransactionRequest;
}

// --- Checkout-abandonment workflow request ---

export interface CheckoutRequest {
  checkout_id: string;
  customer_id: string;
  amount: number;
  currency?: string;
  transaction_id?: string | null;
  checkout_started_at: string; // ISO 8601, timezone-aware
  last_activity_at: string; // ISO 8601, timezone-aware
  payment_attempted?: boolean;
  payment_status?: "success" | "failed" | null;
  previous_recovery_attempts?: number;
}

export interface CheckoutAbandonmentRequest {
  customer?: CustomerRequest | null;
  checkout: CheckoutRequest;
  reference_time?: string | null; // ISO 8601; omit to use server "now"
}

// --- Shared response sub-shapes (engine dataclasses) ---

export interface RiskAssessmentResponse {
  transaction_id: string;
  risk_score: number;
  risk_level: "LOW" | "MEDIUM" | "HIGH";
  revenue_at_risk: number;
  reasons: string[];
}

export interface DiagnosisResultResponse {
  transaction_id: string;
  root_cause: string;
  confidence: number;
  evidence: string[];
  eligible_for_recovery: boolean;
  explanation: string;
}

export interface ActionEstimateResponse {
  action: string;
  recovery_probability: number;
  expected_recovery: number;
  intervention_cost: number;
  expected_net_recovery: number;
}

export interface DecisionResultResponse {
  transaction_id: string;
  recommended_action: string;
  recovery_probability: number;
  expected_recovery: number;
  intervention_cost: number;
  expected_net_recovery: number;
  confidence: number;
  reason: string;
  alternatives: ActionEstimateResponse[];
}

export interface PolicyDecisionResponse {
  transaction_id: string;
  decision: "ALLOW" | "BLOCK" | "MODIFY" | "ESCALATE";
  requested_action: string;
  final_action: string;
  allowed: boolean;
  policy_reasons: string[];
  blocked_rules: string[];
  modified: boolean;
  escalation_required: boolean;
}

export interface SimulationResultResponse {
  simulation_id: string;
  transaction_id: string;
  action: string;
  status: "SUCCESS" | "FAILED" | "SKIPPED" | "BLOCKED";
  success: boolean;
  simulated_recovery_amount: number;
  simulated_cost: number;
  message: string;
  details: Record<string, unknown>;
  timestamp: string;
}

export interface RecoveryAnalyzeResponse {
  transaction_id: string;
  risk: RiskAssessmentResponse;
  diagnosis: DiagnosisResultResponse;
  decision: DecisionResultResponse;
  policy: PolicyDecisionResponse;
  simulation: SimulationResultResponse;
}

export interface AbandonmentAssessmentResponse {
  checkout_id: string;
  is_abandoned: boolean;
  abandonment_reason: string | null;
  abandonment_age_minutes: number;
  amount_at_risk: number;
  explanation: string;
  evidence: string[];
}

export interface CheckoutAbandonmentResponse {
  checkout_id: string;
  abandonment: AbandonmentAssessmentResponse;
  risk: RiskAssessmentResponse | null;
  diagnosis: DiagnosisResultResponse | null;
  decision: DecisionResultResponse | null;
  policy: PolicyDecisionResponse | null;
  simulation: SimulationResultResponse | null;
}

export interface HealthResponse {
  status: string;
  service: string;
}

export interface ApiErrorDetail {
  loc: (string | number)[];
  msg: string;
  type: string;
}

export interface ApiError {
  detail: string | ApiErrorDetail[];
}
