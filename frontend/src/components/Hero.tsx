export default function Hero() {
  return (
    <section className="rounded-lg border border-line bg-white p-6">
      <div className="grid grid-cols-1 gap-6 sm:grid-cols-2">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-risk">The problem</p>
          <p className="mt-1 text-sm text-ink">
            Failed payments and abandoned checkouts cause real, measurable lost revenue.
          </p>
        </div>
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-ledger">What RecoverX does</p>
          <p className="mt-1 text-sm text-ink">
            It detects revenue at risk, diagnoses the failure, reasons about the best recovery action, applies
            deterministic safety rules, takes a bounded simulated action, verifies the result, and measures
            recovered revenue.
          </p>
        </div>
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-safe">The business result</p>
          <p className="mt-1 text-sm text-ink">
            ₹ Revenue Recovered — see the live performance dashboard below.
          </p>
        </div>
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-caution">Why trust it</p>
          <p className="mt-1 text-sm text-ink">
            Every action is policy-controlled, explainable, bounded, simulated, and audited. The AI agent
            recommends — it never bypasses the deterministic Policy/Guardrail engine.
          </p>
        </div>
      </div>
    </section>
  );
}
