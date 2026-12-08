/**
 * Pure, framework-free helper functions used by the result view. Extracted
 * from PipelineResultView specifically so they can be unit tested without
 * rendering React components or touching the DOM.
 */
import type { StageStatus } from "../components/PipelineRail";

export function formatInr(amount: number): string {
  return `₹${amount.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
}

export function riskTone(level: string): StageStatus["tone"] {
  if (level === "HIGH") return "risk";
  if (level === "MEDIUM") return "caution";
  return "safe";
}

export function policyTone(decision: string): StageStatus["tone"] {
  if (decision === "BLOCK") return "risk";
  if (decision === "ESCALATE" || decision === "MODIFY") return "caution";
  return "safe";
}

export function simulationTone(status: string): StageStatus["tone"] {
  if (status === "FAILED" || status === "BLOCKED") return "risk";
  if (status === "SKIPPED") return "neutral";
  return "safe";
}

// --- Phase 15 additions. Purely additive — nothing above this line is
// called by, or needs to know about, anything below it. ---

export function guardrailTone(stopped: boolean): StageStatus["tone"] {
  return stopped ? "risk" : "safe";
}

export function actionLabel(action: string): string {
  return action
    .split("_")
    .map((word) => word.charAt(0) + word.slice(1).toLowerCase())
    .join(" ");
}

export function formatPercent(fraction: number): string {
  return `${Math.round(fraction * 100)}%`;
}
