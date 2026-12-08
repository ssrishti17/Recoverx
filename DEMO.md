# RecoverX — Demo Guide

## Quickstart

See the top-level `README.md`. Short version:

```bash
docker compose up --build      # one container: UI + API on http://localhost:8000
```

Docker was not available in the environment this was built in, so the image
itself was not built there. The same setup (built UI served by the API from one
process) was run and checked directly. Please run `docker compose up --build`
once before a live demo.

## The 2-minute live demo (UI)

1. Header badges: show which integrations are live (LLM, Razorpay Test Mode).
2. Scenario **A**: successful high-value retry. Walk the pipeline rail and open
   "AI Diagnosis & Reasoning". The panel names the provider that wrote the text.
3. Scenario **B**: customer opted out. Guardrails stop it and nothing executes.
   This is the most important safety moment.
4. Scenario **E**: expired card. Guardrails allow a payment link. Click
   **Create Test Mode link**, open the link and pay with a Razorpay test card.
5. Refresh status: the link shows PAID once Razorpay's signed webhook arrives
   (needs a public URL and `RAZORPAY_WEBHOOK_SECRET`).
6. Scroll to the performance dashboard and the safety trade-off (below).

## Suggested demo flow (5 endpoints, ~3 minutes)

1. **Health check** — `GET /api/v1/health` → confirms the service is up.
2. **A normal recovery** — `POST /api/v1/recovery/analyze` with a ₹4,999
   temporary-bank-failure transaction and a strong-history customer → walk
   through Risk → Diagnosis → Decision → Policy → Simulation in the response
   (or in the frontend's pipeline rail).
3. **Safety in action** — repeat with `amount: 80000` → show
   `policy.decision: "ESCALATE"` and that no automated action executes.
4. **What-if comparison** — `POST /api/v1/recovery/what-if` on the same
   transaction → show the ranked strategy table (real output, e.g. from this
   build: `RETRY_PAYMENT` net ₹4,144 > `WAIT_AND_RETRY` ₹3,894 >
   `SEND_PAYMENT_LINK` ₹3,134 > `ESCALATE_TO_HUMAN` ₹1,850).
5. **Evaluation at scale** — `GET /api/v1/evaluation/report?n=5000` → real
   headline numbers (below).

## Real evaluation numbers (5,000 synthetic transactions, seed=42)

Actually generated and run — not fabricated:

| Metric | Value |
|---|---|
| Total transactions evaluated | 5,000 |
| Total revenue at risk | ₹137,501,955.08 |
| Naive baseline ("always retry once") net recovery | ₹40,841,290.62 |
| RecoverX net recovery | ₹6,647,319.15 |

**RecoverX's raw number is lower than the baseline's — and that's the
point, not a flaw.** Breaking down RecoverX's outcomes by policy decision:

| Policy decision | Cases | % | Revenue at risk | Simulated recovery |
|---|---|---|---|---|
| ALLOW | 2,764 | 55.3% | ₹14,930,907 | ₹6,941,596 |
| BLOCK | 1,089 | 21.8% | ₹34,322,426 | ₹0 |
| ESCALATE | 942 | 18.8% | ₹86,752,815 | ₹0 |
| MODIFY | 205 | 4.1% | ₹1,495,807 | ₹0 |

**The honest story:** 40.6% of at-risk revenue (₹121M) sits in cases
RecoverX correctly escalated or blocked — high-value transactions requiring
human approval, retry-limits reached, opted-out customers. The naive
baseline blindly retries all of it and gets simulated credit for some
successes; RecoverX defers those judgment calls to a human rather than
guessing. This is a genuine safety/return tradeoff, presented transparently
— see `README.md`'s Phase 13 section and
`recoverx/evaluation/engine.py`'s module docstring for the full explanation.

## 5-minute pitch structure

**0:00–0:30 — Problem.** Merchants lose revenue to failed payments and
checkout abandonment. Blindly retrying everything is unsafe (contacts
opted-out customers, retries after limits, no human review for high-value
cases) — but doing nothing loses real money.

**0:30–1:00 — Solution.** RecoverX: Detect → Diagnose → Decide → Policy →
Simulate. A safety-gated recovery pipeline where every automated action
passes a policy check before anything happens.

**1:00–2:30 — Live demo.** Run the 5 endpoints above live.

**2:30–3:30 — Evaluation + safety tradeoff.** Also run
`PYTHONPATH=. python3 scripts/baseline_safety_audit.py`: 83% of the baseline's
simulated recovery comes from 279 high-value retries the policy sends to a
human. Present the table above honestly — this is the strongest, most credible part of the pitch precisely
*because* it's not a simple "we win" number. It shows the system reasoning
about risk, not just chasing revenue.

**3:30–4:15 — Safety architecture.** Policy Engine as the one hard gate
between recommendation and execution; human-in-the-loop approval for
escalated cases; every simulated action explicitly labeled as simulated.

**4:15–5:00 — What's next.** A database instead of in-memory storage, real
authentication, sending the reminder and incentive actions through a real
channel, and automated tests against live sandbox APIs.

## Phase 15 demo flow (AI Agent tab, ~2 minutes)

Open the frontend's **"AI Agent (Phase 15)"** tab (now the default tab) and
click through the four `ScenarioPicker` buttons in order:

1. **A — Successful recovery** — high-value temporary failure, strong
   customer history. Watch the pipeline rail go Detect → AI Reason →
   Guardrails (**ALLOWED**) → Simulate (**SUCCESS**). Expand the "AI
   Diagnosis & Reasoning" panel to see the generated reasoning narrative
   and alternative actions considered; expand "Why did the agent choose
   this?" to see the same decision explained as a checklist.
2. **B — Customer opted out** — same shape of failure, but the customer
   opted out of contact. The Guardrails panel shows **BLOCKED**, `STOP
   REASON: CUSTOMER_OPTED_OUT`, and the simulation shows nothing was
   executed. This is the single most important safety scenario in the demo
   — the AI's raw recommendation never reaches the simulator.
3. **C — Retry/contact limit reached** — same idea, blocked for a
   different, equally deterministic reason.
4. **D — Permanent failure** — invalid payment details; no aggressive
   retry is attempted, a safe alternative is chosen instead.

Scroll down past any result to the always-visible **RecoverX Performance**
dashboard — the batch evaluation's ₹ Revenue Recovered number, computed
live from the real Phase 15 pipeline on demand (not cached, not invented).

## What this demo does NOT claim

- No real money moves. Recovery figures are `simulated_*`, and the only real
  external call is a Razorpay **Test Mode** Payment Link.
- No real customer was contacted at any point in building or testing this.
- The evaluation dataset is synthetic (Phase 13), not real merchant data.
- The AI reasoning text comes from a real LLM only when `RECOVERX_LLM_PROVIDER=openai`
  and a key are set; otherwise it is generated by an offline template. The
  response's `provider` field always says which one wrote it.
- The live OpenAI and Razorpay calls are covered by tests with mocked HTTP,
  not by automated tests against the real services.
