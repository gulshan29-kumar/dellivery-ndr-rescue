# Dellivery NDR Rescue

I built Dellivery NDR Rescue to turn failed COD deliveries (NDRs) into confirmed rescues—rescheduled slots, updated addresses, prepaid switches, or clean RTOs—without risking duplicate TMS mutations or unvetted LLM replies.

Customers interact in **English, Hinglish, Hindi, or Tamil** over a WhatsApp-style web simulator (with an optional browser voice fallback), while operators manage everything from a live Ops Console with one-click human takeover, audit timelines, and manual TMS overrides.

- **Repo:** [github.com/gulshan29-kumar/dellivery-ndr-rescue](https://github.com/gulshan29-kumar/dellivery-ndr-rescue)
- **Live URL:** `https://<your-project>.vercel.app` *(update with your deployed URL)*
- **Architecture & trade-offs:** [ARCHITECTURE.md](./ARCHITECTURE.md)
- **Discovery notes:** [docs/discovery.md](./docs/discovery.md)
- **Latest eval output:** [docs/eval_report.md](./docs/eval_report.md)

---

## What's inside

- **Constrained multilingual FSM (`backend/agent.py`):** Groq (`openai/gpt-oss-120b`) extracts structured JSON (`intent`, `language_script`, `day_offset`, `slot`, address fields, flags, and reply text), while Python owns every state transition, confirmation step, and TMS write.
- **Deterministic safety gates (`backend/safety.py`):** PII is masked before prompts and logs. `STOP`/`UNSUBSCRIBE` opt-outs, prohibited discount/refund promises, script checks, and 6-digit Indian pincode validation run outside the model.
- **Resilient TMS client (`backend/tms_client.py`):** Independent 25 RPM/key token bucket, bounded backoff on `429`/`5xx`, IST date validation (today through +3 days, no Sundays), an idempotent write-back ledger keyed by `sha256(awb + action + canonical_payload)`, and read-before-retry reconciliation after dropped or `5xx` write responses.
- **Dispatch Studio UI (`frontend/`):** React + Vite + Tailwind Ops Console and Customer Simulator featuring a one-click Demo login, live KPI manifest, quick filter chips (`All / Active / Ops / Rescued / RTO`), `/` AWB search, `Live · 15s` auto-refresh, copyable waybill details, 4 one-click scenario cards (`01`–`04`), language-aware sample reply chips, browser speech-to-text voice fallback, and a per-brand policy editor.
- **Sync eval hooks & chaos harness (`backend/routes_eval.py`, `eval/run_eval.py`):** Exposes `/api/eval/conversations` with synchronous TMS writes and an offline chaos runner that injects `500`s and dropped write responses against an in-memory TMS.

---

## Running it locally

### Windows PowerShell

```powershell
py -3.11 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r backend\requirements.txt

Copy-Item .env.example .env
# Fill in DEFAULT_TMS_API_KEY and GROQ_API_KEY in .env

npm install
npm run build
.\venv\Scripts\uvicorn.exe backend.main:app --reload --port 8000
```

### Linux / macOS

```bash
python3.11 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
pip install -r backend/requirements.txt

cp .env.example .env
# Fill in DEFAULT_TMS_API_KEY and GROQ_API_KEY in .env

npm install
npm run build
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000**. FastAPI serves the built `frontend/dist` bundle directly at `/`, so there's no CORS setup needed.

For frontend hot-reload while editing `frontend/src/`:
- Terminal 1: `uvicorn backend.main:app --reload --port 8000`
- Terminal 2: `npm run dev` (proxies `/api` and `/health` to port `8000`)

### Demo login

- Click **Enter Demo Workspace** on the sign-in screen, or use:
  - Email: `ops@dellivery.in`
  - Password: `dellivery123`
- Override these anytime with `DEMO_OPS_EMAIL` and `DEMO_OPS_PASSWORD`.

---

## Environment variables

Copy [.env.example](./.env.example) to `.env` locally, or set them in your hosting dashboard. Never commit `.env` or real keys.

| Variable | Needed for | Default / note |
|---|---|---|
| `TMS_BASE_URL` | TMS calls | `https://d2fx6o52qv8n2b.cloudfront.net` |
| `DEFAULT_TMS_API_KEY` | Ops sync & simulator | Required for live TMS calls |
| `GROQ_API_KEY` | Agent turns | Required for live AI replies |
| `GROQ_MODEL` | Groq chat model | `openai/gpt-oss-120b` |
| `EVAL_HOOKS_ENABLED` | `/api/eval/*` routes | `false` (`true` to enable eval hooks) |
| `DATABASE_URL` | Persistence | `sqlite:///./dellivery.db` (auto-remaps to `sqlite:////tmp/dellivery.db` on Vercel; `postgres://` / `postgresql://` normalize to `postgresql+psycopg://`) |
| `DEMO_OPS_EMAIL` | Ops login | `ops@dellivery.in` |
| `DEMO_OPS_PASSWORD` | Ops login | `dellivery123` |
| `OPS_SESSION_SECRET` | Signed session cookies | Set a long random string in production/serverless so sessions survive cold starts |
| `GROQ_INPUT_USD_PER_1M` | Cost estimate | `0.59` (illustrative default) |
| `GROQ_OUTPUT_USD_PER_1M` | Cost estimate | `0.79` (illustrative default) |
| `USD_TO_INR` | Cost estimate | `86.0` (illustrative default) |
| `PORT` | Container runtime | `8000` |

---

## Deploying

### Vercel (multi-service)

[vercel.json](./vercel.json) defines two services in one project:
- `backend` (FastAPI at `.`, entrypoint [api/index.py](./api/index.py), dependencies in [requirements.txt](./requirements.txt)) routed on `/api/(.*)` and `/health`.
- `frontend` (Vite at `frontend/`) routed on `/(.*)`. It uses `npm install --no-package-lock --include=optional` so Linux optional binaries like `@rollup/rollup-linux-x64-gnu` install cleanly even when the root lockfile is generated on Windows.

Add your env vars in Vercel Project Settings (`TMS_BASE_URL`, `DEFAULT_TMS_API_KEY`, `GROQ_API_KEY`, `GROQ_MODEL`, `EVAL_HOOKS_ENABLED`, `DATABASE_URL`, `OPS_SESSION_SECRET`). For persistent data across serverless cold starts, use a hosted PostgreSQL URL (Neon/Supabase) instead of `sqlite:////tmp/dellivery.db`.

### Docker

```bash
docker build -t dellivery-ndr-rescue .
docker run --rm -p 8000:8000 \
  -e PORT=8000 \
  -e DATABASE_URL=sqlite:///./dellivery.db \
  -e GROQ_API_KEY=your_groq_key \
  -e DEFAULT_TMS_API_KEY=your_tms_key \
  -e OPS_SESSION_SECRET=your_random_secret \
  dellivery-ndr-rescue
```

---

## Eval hooks API

When `EVAL_HOOKS_ENABLED=true`:

```bash
# Start a conversation
curl -X POST http://127.0.0.1:8000/api/eval/conversations \
  -H 'Content-Type: application/json' \
  -d '{"awb":"CONV001","tms_api_key":"your_tms_key"}'

# Send a customer reply (runs agent + TMS write-back synchronously)
curl -X POST http://127.0.0.1:8000/api/eval/conversations/1/messages \
  -H 'Content-Type: application/json' \
  -d '{"text":"Flat 302, Shanti Apartments, near SBI ATM, 560038"}'
```

---

## Testing & evaluation

```bash
# Unit & integration tests (57 tests)
python -m pytest -q

# Frontend production build
npm run build

# Offline chaos evaluator
python eval/run_eval.py --limit 30 --concurrency 1
python eval/run_eval.py --concurrency 1
```

**Current eval status:** All 57 automated tests pass, the frontend builds cleanly, and live Groq extraction (`openai/gpt-oss-120b`) plus TMS `GET /v1/ndr` calls are verified working. The most recent 30-sample chaos replay in [docs/eval_report.md](./docs/eval_report.md) hit Groq `RateLimitError` on 24/30 dialogues under the free-tier quota, so I kept that report as-is instead of publishing estimated accuracy or cost figures. Running `--concurrency 1` after the quota resets (or on a higher-tier key) will populate the clean numbers.

---

## What I'd do next

- Attach persistent PostgreSQL and move pincode cache + per-key token buckets to a shared store (Redis/Postgres) before scaling horizontally.
- Replace the WhatsApp web adapter and browser speech fallback with Meta WABA and real telephony webhooks.
- Store eval session TMS keys in the database rather than memory so multi-instance serverless eval calls stay stateless.
- Re-run the full 300-dialogue chaos suite on a higher-quota Groq tier and tune Hinglish/Hindi edge cases from `eval/failures.json`.

---

## AI usage log

I used AI coding assistants during development for scaffolding, refactoring, test drafts, and UI polish, while owning architecture decisions, verification, and debugging:

| Area | AI assistance | My ownership & verification |
|---|---|---|
| Backend & APIs | Initial FastAPI routes, SQLAlchemy models, Pydantic schemas | Matched contracts in `reference/`, wired env handling, session cookie proxy checks, and sync eval hooks |
| TMS resilience & safety | Draft retry, cache, masking, and test patterns | Owned canonical idempotency key, read-before-retry reconciliation, IST date rules, and `CONV009` opt-out fix |
| Frontend & UX | React/Vite/Tailwind components and Dispatch Studio styling | Verified builds, fixed redundant list refetching, added quick-start flows, scenario cards, and mobile layout |
| Deployment & eval | Vercel multi-service config, Dockerfile tweaks, chaos runner | Diagnosed missing Groq model (`llama-3.3-70b-versatile` → `openai/gpt-oss-120b`), fixed Rollup Linux install, resolved Mermaid syntax error, and reported eval rate-limit results honestly |

---

## Repo layout

```text
api/              Vercel FastAPI entrypoint
backend/          FastAPI app, FSM agent, safety gates, TMS client, SQLAlchemy models
frontend/         React + Vite + Tailwind Dispatch Studio UI
eval/             Chaos replay evaluator and failure dump
tests/            Pytest suites (TMS, safety, eval hooks, runner, ops API)
docs/             Discovery notes and generated eval report
reference/        Problem brief, contracts, and seed data
ARCHITECTURE.md   System diagrams, reconciliation flow, schema, trade-offs
vercel.json       Vercel multi-service routing config
Dockerfile        Multi-stage container build
requirements.txt  Runtime Python deps for Vercel
```
