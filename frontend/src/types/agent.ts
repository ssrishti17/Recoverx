/**
 * Phase 15 types — mirror recoverx/api/schemas/agent.py field-for-field.
 * Additive only: nothing in ./recovery.ts is imported or changed here except
 * by reference (AgentAnalyzeRequest reuses RecoveryAnalyzeRequest's shape).
 */
import type { RecoveryAnalyzeRequest } from "./recovery";

export type AgentAnalyzeRequest = RecoveryAnalyzeRequest;

// --- AI Agent (Part 1) ---

export interface AlternativeActionResponse {
  action: string;
  score: number;
}

export interface AgentResultResponse {
  transaction_id: string;
  diagnosis: string;
  confidence: number;
  evidence: string[];
  recommended_action: string;
  reasoning: string;
  alternative_actions: AlternativeActionResponse[];
  provider: string;
}

// --- Guardrails (Part 3) ---

export interface GuardrailCheckResponse {
  rule: string;
  passed: boolean;
  message: string;
}

export interface GuardrailResultResponse {
  transaction_id: string;
  checks: GuardrailCheckResponse[];
  stopped: boolean;
  stop_reason: string | null;
  final_action: string;
  allowed: boolean;
  narrowed: boolean;
  summary: "ALLOWED" | "BLOCKED";
}

// --- Merchant policy (Part 4) ---

export interface MerchantPolicyResponse {
  max_retries: number;
  min_recovery_probability: number;
  min_expected_recovery_value: number;
  allowed_actions: string[];
  customer_opt_out_protection: boolean;
  automatic_action_enabled: boolean;
}

// --- Explainability (Part 2) ---

export interface AlternativeScoreResponse {
  action: string;
  score: number;
  selected: boolean;
  note?: string | null;
}

export interface ExplanationResponse {
  transaction_id: string;
  headline: string;
  selected_action: string;
  stopped: boolean;
  stop_reason: string | null;
  reasons: string[];
  alternatives: AlternativeScoreResponse[];
}

// --- Audit timeline (Part 5) ---

export interface AuditEventResponse {
  case_id: string;
  event_type: string;
  actor: string;
  previous_state: string | null;
  new_state: string | null;
  reason: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

// --- Re-exported sub-shapes reused verbatim from the Phase 7 schema ---

export type {
  RiskAssessmentResponse,
  DiagnosisResultResponse,
  DecisionResultResponse,
  ActionEstimateResponse,
  PolicyDecisionResponse,
  SimulationResultResponse,
} from "./recovery";

import type {
  RiskAssessmentResponse,
  DiagnosisResultResponse,
  DecisionResultResponse,
  PolicyDecisionResponse,
  SimulationResultResponse,
} from "./recovery";

// --- Combined single-transaction response (Part 8) ---

export interface AgentAnalyzeResponse {
  transaction_id: string;
  risk: RiskAssessmentResponse;
  diagnosis: DiagnosisResultResponse;
  agent: AgentResultResponse;
  decision: DecisionResultResponse;
  policy: PolicyDecisionResponse;
  guardrails: GuardrailResultResponse;
  simulation: SimulationResultResponse;
  explanation: ExplanationResponse;
  audit_timeline: AuditEventResponse[];
}

// --- Batch evaluation (Part 6 & 7) ---

export interface AgentEvaluationReportResponse {
  total_cases: number;
  total_revenue_at_risk: number;
  eligible_cases: number;
  recovery_attempts: number;
  successful_recoveries: number;
  recovery_rate: number | null;
  revenue_recovered: number;
  revenue_recovery_percentage: number;
  blocked_actions: number;
  customer_opt_outs: number;
  stopped_cases: number;
  average_recovery_value: number;
}

// --- Razorpay Test Mode + integrations status (additive) ---
export interface IntegrationsStatus {
  llm: { provider: string; live: boolean };
  razorpay: { configured: boolean; mode: string; webhook_secret_set: boolean };
  simulation_only_without_keys: boolean;
}

export interface PaymentLinkRecord {
  transaction_id: string;
  link_id: string;
  short_url: string;
  status: string; // created | paid | expired | cancelled
  amount: number;
  currency: string;
  mode: string;
  created_at: string;
  paid_at: string | null;
}
