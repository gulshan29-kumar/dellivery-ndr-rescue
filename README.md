# Dellivery NDR Rescue

A five-day MVP for converting non-delivery reports into confirmed delivery rescues. The system combines a resilient TMS client, deterministic delivery safety gates, a Groq-backed constrained FSM, a WhatsApp-style customer simulator, and a live operations console.

- **Live URL:** `[Add deployed URL here]`
- **Repository:** Dellivery NDR Rescue
- **Architecture:** [ARCHITECTURE.md](./ARCHITECTURE.md)
- **Discovery brief:** [docs/discovery.md](./docs/discovery.md)
- **Evaluation report:** [docs/eval_report.md](./docs/eval_report.md)

## What it does

- Polls open NDRs; webhooks are optional hints, never truth.
- Masks PII before Groq prompts and logs.
- Uses exact language/script output for English, Roman Hinglish, Devanagari Hindi, and Tamil.
- Confirms re-attempt, address, prepaid, and RTO outcomes before mutation.
- Uses deterministic STOP/UNSUBSCRIBE and prohibited-promise gates.
- Sends at most one reminder, then escalates to Ops.
- Reconciles dropped or failed TMS writes by checking shipment state before retry.
- Gives operators metrics, conversation filters, timelines, takeover, manual replies, and TMS overrides.

## Local quickstart

### Windows PowerShell

```powershell
# 1. Create an environment
py -3.11 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r backend\requirements.txt

# 2. Configure local values
Copy-Item .env.example .env

# 3. Build the frontend
cd frontend
npm install
npm run build
cd ..

# 4. Run FastAPI
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>.

### Linux / macOS

```bash
python3.11 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
pip install -r backend/requirements.txt
cp .env.example .env

cd frontend
npm install
npm run build
cd ..

python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>.

### One command from repository root

```bash
npm install
npm run build
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

## Demo access

- Test login: `ops@dellivery.in`
- Test password: `dellivery123`
- The login card also provides **One-Click Demo Access**, which is useful for incognito reviewers.
- The demo credentials are non-production placeholders and can be replaced with `DEMO_OPS_EMAIL` / `DEMO_OPS_PASSWORD`.

## Environment variables

Copy [.env.example](./.env.example) to `.env` or set variables in the deployment platform. Placeholder values are not real secrets.

| Variable | Required | Default / behavior |
|---|---:|---|
| `TMS_BASE_URL` | No | `https://d2fx6o52qv8n2b.cloudfront.net` |
| `DEFAULT_TMS_API_KEY` | Live TMS / simulator | Empty locally |
| `GROQ_API_KEY` | Customer-agent turns | Empty locally |
| `GROQ_MODEL` | No | `llama-3.3-70b-versatile` |
| `EVAL_HOOKS_ENABLED` | Eval API | Set `true` to expose eval conversation hooks |
| `DATABASE_URL` | No | `sqlite:///./dellivery.db`; production: PostgreSQL URL |
| `DEMO_OPS_EMAIL` | No | `ops@dellivery.in` |
| `DEMO_OPS_PASSWORD` | No | `dellivery123` |
| `OPS_SESSION_SECRET` | Recommended | Blank uses a process-local random key |
| `GROQ_INPUT_USD_PER_1M` | No | Illustrative `0.59` |
| `GROQ_OUTPUT_USD_PER_1M` | No | Illustrative `0.79` |
| `USD_TO_INR` | No | Illustrative `86.0` |
| `PORT` | Deployment | Docker/runtime default `8000` |

Never commit `.env`, API keys, database credentials, or customer PII.

For PostgreSQL:

```env
DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/DBNAME
```

The app converts `postgresql://` to the SQLAlchemy psycopg form.

## Eval Hook contract

Eval hooks are enabled only when:

```env
EVAL_HOOKS_ENABLED=true
GROQ_API_KEY=replace_with_your_groq_api_key
```

### 1. Create an eval conversation

```bash
curl -X POST http://127.0.0.1:8000/api/eval/conversations \
  -H 'Content-Type: application/json' \
  -d '{"awb":"CONV001","tms_api_key":"replace_with_tms_key"}'
```

Response:

```json
{
  "conversation_id": "1",
  "messages": [{"text": "Hi, we're contacting you about the delivery address..."}]
}
```

The route fetches `GET /v1/ndr?awb=...`, falls back to `GET /v1/shipments/{awb}`, creates a conversation, and starts the agent with a failure-reason-specific opener.

### 2. Send a customer turn

```bash
curl -X POST http://127.0.0.1:8000/api/eval/conversations/1/messages \
  -H 'Content-Type: application/json' \
  -d '{"text":"The address is wrong. It is Flat 302, Shanti Apartments, Sector 21, near SBI ATM, pincode 560038"}'
```

Optional confirmation:

```bash
curl -X POST http://127.0.0.1:8000/api/eval/conversations/1/messages \
  -H 'Content-Type: application/json' \
  -d '{"text":"Yes, correct"}'
```

Response:

```json
{
  "messages": [{"text": "Your delivery address has been updated."}]
}
```

The eval message path runs the agent and TMS write-back synchronously; it does not defer writes to `BackgroundTasks`.

### Windows PowerShell equivalent

```powershell
Invoke-RestMethod `
  -Uri http://127.0.0.1:8000/api/eval/conversations `
  -Method Post `
  -ContentType 'application/json' `
  -Body '{"awb":"CONV001","tms_api_key":"replace_with_tms_key"}'

Invoke-RestMethod `
  -Uri http://127.0.0.1:8000/api/eval/conversations/1/messages `
  -Method Post `
  -ContentType 'application/json' `
  -Body '{"text":"Yes, correct"}'
```

## Offline chaos evaluator

```bash
python eval/run_eval.py --limit 30
python eval/run_eval.py --concurrency 1
python eval/run_eval.py --concurrency 2
```

The evaluator uses the real `backend/agent.py`, an in-memory chaos TMS, deterministic seed control, and configurable Groq/FX estimates. It writes:

- `eval/failures.json`
- `docs/eval_report.md`

Live Groq runs require `GROQ_API_KEY`. TMS pricing estimates are not authoritative; update `GROQ_INPUT_USD_PER_1M`, `GROQ_OUTPUT_USD_PER_1M`, and `USD_TO_INR` from the current Groq Console pricing page.

## Production Docker

Build and run:

```bash
docker build -t dellivery-ndr-rescue .
docker run --rm -p 8000:8000 \
  -e PORT=8000 \
  -e DATABASE_URL=sqlite:///./dellivery.db \
  -e GROQ_API_KEY=replace_with_your_groq_api_key \
  -e DEFAULT_TMS_API_KEY=replace_with_your_tms_api_key \
  -e OPS_SESSION_SECRET=replace_with_a_long_random_value \
  dellivery-ndr-rescue
```

Windows PowerShell:

```powershell
docker build -t dellivery-ndr-rescue .
docker run --rm -p 8000:8000 `
  -e PORT=8000 `
  -e DATABASE_URL=sqlite:///./dellivery.db `
  -e GROQ_API_KEY=replace_with_your_groq_api_key `
  -e DEFAULT_TMS_API_KEY=replace_with_your_tms_api_key `
  -e OPS_SESSION_SECRET=replace_with_a_long_random_value `
  dellivery-ndr-rescue
```

For cloud platforms, set `DATABASE_URL` to PostgreSQL. The container binds to `$PORT`, defaulting to 8000.

## Tests

```bash
python -m pytest -q
```

Targeted suites:

```bash
python -m pytest tests/test_tms_client.py tests/test_safety.py tests/test_eval_hooks.py tests/test_ops_api.py tests/test_eval_runner.py -q
```

Frontend build:

```bash
npm run build
```

The Vite bundle is written to `frontend/dist`, and FastAPI serves it at `/` with no CORS configuration required.

## Feature Status Table

| ID | Item | Status | Evidence |
|---|---|---|---|
| M1 | TMS polling and paginated NDR ingestion | Implemented | [tms_client.py](./backend/tms_client.py), [discovery.md](./docs/discovery.md) |
| M2 | Groq JSON FSM, 4 languages, confirmations | Implemented | [agent.py](./backend/agent.py), [test_eval_hooks.py](./tests/test_eval_hooks.py) |
| M3 | PII masking and deterministic safety gates | Implemented | [safety.py](./backend/safety.py), [test_safety.py](./tests/test_safety.py) |
| M4 | Resilient writes, ledger, reconcile, IST validation | Implemented | [tms_client.py](./backend/tms_client.py), [test_tms_client.py](./tests/test_tms_client.py) |
| M5 | Eval hooks and chaos evaluator | Implemented / live benchmark needs valid Groq key | [routes_eval.py](./backend/routes_eval.py), [run_eval.py](./eval/run_eval.py), [test_eval_runner.py](./tests/test_eval_runner.py) |
| M6 | Ops console and metrics | Implemented | [routes_ops.py](./backend/routes_ops.py), [test_ops_api.py](./tests/test_ops_api.py), React UI in [frontend/src/App.jsx](./frontend/src/App.jsx) |
| G1 | WhatsApp-style customer simulator / live TMS actions | Implemented | [App.jsx](./frontend/src/App.jsx), [routes_ops.py](./backend/routes_ops.py) |
| G2 | Per-brand config modal and persisted settings | Implemented | [brand_config.py](./backend/brand_config.py), [routes_ops.py](./backend/routes_ops.py) |
| Bonus | Browser voice fallback modal + text fallback | Implemented as browser demo; real outbound provider not connected | [App.jsx](./frontend/src/App.jsx), `/api/ops/voice-answer/{conversation_id}` |
| Bonus | Docker multi-stage deployment | Implemented | [Dockerfile](./Dockerfile), [.dockerignore](./.dockerignore) |
| Evidence | Discovery and evaluation artifacts | Discovery complete; smoke report transparent | [docs/discovery.md](./docs/discovery.md), [docs/eval_report.md](./docs/eval_report.md), [eval/failures.json](./eval/failures.json) |

The generated 30-sample report is an environment smoke run with Groq `NotFoundError`s and 24 runtime failures. It is retained as failure evidence, not as a passing benchmark. The evaluator and API unit tests are implemented and passing; a final live replay requires a valid Groq key and available model/deployment.

## AI Usage Log

| Work area | GitHub Copilot / AI assistance | Engineering ownership / manual verification |
|---|---|---|
| Backend and frontend scaffolding | Generated initial FastAPI modules, SQLAlchemy models, React/Vite/Tailwind structure, and route shells | Reviewed contracts against [reference/](./reference/) docs; adjusted field names, enums, API boundaries, and auth behavior manually |
| UI implementation | Drafted two-tab console, KPI cards, filters, modals, Web Speech integration, and responsive styling | Verified login, demo access, and console navigation in the browser; corrected sign-in prefill and credential visibility |
| TMS resilience | Proposed retry, cache, ledger, payload, and test patterns | Defined/owned canonical ledger key, read-before-retry reconciliation behavior, deterministic write payloads, and IST validation |
| Agent safety | Generated initial PII, opt-out, and promise implementations/tests | Owned `CONV009` false opt-out fix; restricted opt-out phrases and separate abuse/RTO behavior; ran safety cases |
| Evaluation | Drafted evaluator metrics, JSON report, chaos adapter, and summary tables | Diagnosed 30-sample `NotFoundError` runtime failures, kept failure evidence honest, and separated smoke evidence from passing claims |
| Testing and docs | Drafted test cases and documentation structure | Added/remediated API tests, ran full suites/builds, checked static serving, Docker config, and placeholders |

No third-party secrets or customer PII were intentionally written to source or AI logs. PII masking and redaction filters are retained in runtime code.

## Repository layout

```text
backend/       FastAPI, FSM agent, TMS client, safety, SQLAlchemy, ops/eval APIs
frontend/      React + Vite + Tailwind source and production dist
reference/     Ground-truth brief, transcript, TMS contract, seed datasets
docs/          Discovery brief and generated evaluation report
eval/          Real-agent chaos replay runner and mismatch output
tests/         TMS, safety, eval, runner, and ops API tests
ARCHITECTURE.md System architecture, reconciliation, data model, trade-offs
Dockerfile     Multi-stage frontend + FastAPI container
.env.example   Placeholder-only environment template
```
