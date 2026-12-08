import { describe, it, expect } from "vitest";
import { formatInr, riskTone, policyTone, simulationTone, guardrailTone, actionLabel, formatPercent } from "./format";

describe("formatInr", () => {
  it("formats a whole number with the rupee symbol and Indian grouping", () => {
    expect(formatInr(4999)).toBe("₹4,999");
  });

  it("formats a large number with correct Indian-style grouping", () => {
    expect(formatInr(75000)).toBe("₹75,000");
  });

  it("keeps decimal places when present", () => {
    expect(formatInr(249.95)).toBe("₹249.95");
  });

  it("formats zero correctly", () => {
    expect(formatInr(0)).toBe("₹0");
  });
});

describe("riskTone", () => {
  it("maps HIGH to risk", () => {
    expect(riskTone("HIGH")).toBe("risk");
  });
  it("maps MEDIUM to caution", () => {
    expect(riskTone("MEDIUM")).toBe("caution");
  });
  it("maps LOW to safe", () => {
    expect(riskTone("LOW")).toBe("safe");
  });
  it("defaults unrecognized levels to safe rather than crashing", () => {
    expect(riskTone("SOMETHING_UNEXPECTED")).toBe("safe");
  });
});

describe("policyTone", () => {
  it("maps BLOCK to risk", () => {
    expect(policyTone("BLOCK")).toBe("risk");
  });
  it("maps ESCALATE to caution", () => {
    expect(policyTone("ESCALATE")).toBe("caution");
  });
  it("maps MODIFY to caution", () => {
    expect(policyTone("MODIFY")).toBe("caution");
  });
  it("maps ALLOW to safe", () => {
    expect(policyTone("ALLOW")).toBe("safe");
  });
});

describe("simulationTone", () => {
  it("maps FAILED to risk", () => {
    expect(simulationTone("FAILED")).toBe("risk");
  });
  it("maps BLOCKED to risk", () => {
    expect(simulationTone("BLOCKED")).toBe("risk");
  });
  it("maps SKIPPED to neutral", () => {
    expect(simulationTone("SKIPPED")).toBe("neutral");
  });
  it("maps SUCCESS to safe", () => {
    expect(simulationTone("SUCCESS")).toBe("safe");
  });
});

// --- Phase 15 additions ---

describe("guardrailTone", () => {
  it("maps stopped=true to risk", () => {
    expect(guardrailTone(true)).toBe("risk");
  });
  it("maps stopped=false to safe", () => {
    expect(guardrailTone(false)).toBe("safe");
  });
});

describe("actionLabel", () => {
  it("title-cases a single-word action", () => {
    expect(actionLabel("RETRY")).toBe("Retry");
  });
  it("title-cases and space-separates a multi-word action", () => {
    expect(actionLabel("RETRY_PAYMENT")).toBe("Retry Payment");
  });
  it("handles DO_NOT_CONTACT", () => {
    expect(actionLabel("DO_NOT_CONTACT")).toBe("Do Not Contact");
  });
});

describe("formatPercent", () => {
  it("formats a fraction as a rounded percentage", () => {
    expect(formatPercent(0.91)).toBe("91%");
  });
  it("rounds to the nearest whole percent", () => {
    expect(formatPercent(0.715)).toBe("72%");
  });
  it("formats zero correctly", () => {
    expect(formatPercent(0)).toBe("0%");
  });
});
