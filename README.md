# RecoverX: AI Revenue Recovery Agent

An AI agent that finds failed payments and abandoned checkouts, works out why they failed, picks the best recovery action, and only acts inside hard safety rules, with a real **Razorpay Test Mode Payment Link** as the final step.

Built for the Razorpay AI Buildathon, **Track 3: AI Revenue Recovery**.

![RecoverX dashboard](docs/dashboard.png)

## What it does

```
DETECT → DIAGNOSE → REASON → DECIDE → GUARD → ACT → VERIFY → MEASURE → AUDIT
```

1. **Detect** failed payments and abandoned checkouts and score the revenue at risk.
2. **Diagnose** the root cause (expired card, insufficient funds, bank failure, abandonment...) with evidence and a confidence score.
3. **Reason**: an LLM writes the plain-English explanation. It can only explain; it cannot change the diagnosis or the action.
4. **Decide** the recovery action with the best expected net recovery (retry, wait, payment link, reminder, incentive, or human).
5. **Guard**: a deterministic policy engine and guardrails (opt-out, contact limits, high-value cases) can block, narrow or escalate any action.
6. **Act**: if a payment link is allowed, create a real Razorpay Test Mode link.
7. **Verify**: Razorpay's signed webhook confirms payment and the case flips to PAID.
8. **Measure and audit**: every step is written to a timeline.

**The rule the whole design follows: AI recommends, deterministic code decides what is allowed.**

## What is real and what is simulated

| Part | Status |
|---|---|
| Risk, diagnosis, decision, policy, guardrails | Real, deterministic code with 400+ tests |
| LLM reasoning narrative | **Real** when `RECOVERX_LLM_PROVIDER=openai` and a key are set. Output is validated and falls back to the deterministic text on any error. The response says which one produced the text. |
| Razorpay Payment Link | **Real Razorpay Test Mode API.** Live keys (`rzp_live_`) are refused. No real money moves. |
| Webhook confirmation | Real HMAC-SHA256 signature check, duplicate events ignored |
| Retry, reminder, incentive actions | **Simulated.** No message or retry is actually sent. Every result says SIMULATED. |
| Customers and transactions | Synthetic (5,000 generated cases, seed 42) |

With no keys set, the app runs fully offline in simulation mode.

## Run it

**Docker (one container, UI and API on one port):**
```bash
docker compose up --build
# open http://localhost:8000
```

**Without Docker** (Python 3.11 or 3.12, Node 20):
```bash
pip install -r requirements.txt
uvicorn recoverx.api.app:app --reload        # API on http://127.0.0.1:8000/docs

cd frontend && npm install && npm run dev    # UI on http://localhost:5173
```

### Turn on the real integrations (optional)

Copy `.env.example` to `.env` and fill in what you have:

| Variable | Purpose |
|---|---|
| `RECOVERX_LLM_PROVIDER=openai`, `RECOVERX_LLM_API_KEY` | Real LLM narrative (`RECOVERX_LLM_MODEL` optional) |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` | Test Mode keys from the Razorpay dashboard (must start with `rzp_test_`) |
| `RAZORPAY_WEBHOOK_SECRET` | Secret for the webhook below |
| `RECOVERX_DB_PATH` | Optional SQLite file for payment links and webhook history (the Docker image sets it to `/data/recoverx.db`) |
| `RECOVERX_TRUST_PROXY=1` | Set behind a reverse proxy so rate limits use the real client IP (`render.yaml` sets it) |

For the webhook, in the Razorpay Test Mode dashboard add `https://<your-host>/api/v1/webhooks/razorpay`, enable the `payment_link.paid` event and use the same secret.

The header badges in the UI show which integrations are live.

### Deploy a public link

The included `render.yaml` deploys the single container on Render's free tier. Add the environment variables above in the Render dashboard, deploy, and share the URL.

## Try it in 2 minutes

Open the UI and click the demo scenarios:
- **A** successful high-value retry.
- **B** customer opted out: guardrails stop it, nothing executes.
- **C** contact limit reached: blocked.
- **D** invalid payment details: no aggressive retry.
- **E** expired card: payment link allowed. Click **Create Test Mode link**, open it and pay with a Razorpay test card.

## Safety design

- The LLM never picks the diagnosis, confidence or action. Its text is rejected if it recommends any action other than the engine's.
- The payment-link route re-checks policy and guardrails on the server. A button click cannot bypass them.
- Cases waiting for human approval cannot get a link.
- One link per transaction. Repeat calls return the same link.
- Webhooks must carry a valid signature, and replayed events are ignored.
- Secrets come from the environment only and are never returned by the API.
- Per-client rate limits protect the LLM, Razorpay and evaluation endpoints on a public URL (429 with `Retry-After`).
- A payment confirmed by webhook after a restart is still recorded, because links and processed events are saved to SQLite.

## Results on synthetic data

`GET /api/v1/agent/evaluation/report?n=5000&seed=42`:

| Metric | Value |
|---|---|
| Cases | 5,000 |
| Revenue at risk | ₹137.5M |
| Recovery attempts / successes | 2,316 / 954 (41.19% of attempts) |
| Simulated revenue recovered | ₹6.94M (5.05% of revenue at risk) |
| Blocked actions / stopped cases | 1,274 / 2,674 |

These are simulated outcomes on generated data, not real business results.

**The naive "always retry once" baseline simulates more recovery than RecoverX.** `scripts/baseline_safety_audit.py` shows why: 83% of the baseline's simulated recovery (₹34.0M of ₹40.9M) comes from 279 high-value retries that the default policy sends to a human for approval. RecoverX simulates no recovery for those until approved. This is a trade between return and control, not a claim that the baseline's retries were wrong.

```bash
PYTHONPATH=. python3 scripts/baseline_safety_audit.py
```

## Tests

```bash
python -m pytest -q              # 443 backend tests (or: python -m unittest discover -s tests -t .)
cd frontend && npm test          # 24 frontend tests
```

The LLM and Razorpay code is tested against mocked HTTP responses, and the tests were checked by deliberately breaking the safety checks. CI runs both suites on every push.

## Known limitations

- Analysis results are stored in memory and reset on restart. Only payment links and processed webhook events can be saved to SQLite (`RECOVERX_DB_PATH`), and that file survives only if the disk does (a Docker volume or a paid persistent disk; Render's free plan resets it).
- No login. The API is a demo and must not be exposed with real data.
- The live OpenAI and Razorpay calls have been tested with mocked responses; run them once with your own keys to confirm in your environment.
- Only the payment link is real. Other recovery actions are simulated.
- Data is synthetic.

## Project layout

```
recoverx/            risk_engine, diagnosis, decision, policy, guardrails,
                     agent (+ llm_provider), payments (Razorpay), simulator,
                     evaluation, audit, api (FastAPI routes)
frontend/            React + TypeScript + Vite + Tailwind
tests/               pytest suites
scripts/             baseline_safety_audit.py
docs/PHASES.md       phase-by-phase build history
DEMO.md              demo and pitch guide
SECURITY.md          security notes
```

## Built by

Srishti Sharma and Vishal Sharma, B.Tech students at JECRC Foundation, Jaipur. Built with Claude Code and Cursor.

## License

MIT
