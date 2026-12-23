# Dellivery NDR Rescue — Engineering Rules

## Ground Truth Files
- Always read `reference/README.md`, `reference/client_brief.md`, `reference/kickoff_transcript.md`, `reference/tms_docs.txt`, `reference/ndr_events.jsonl`, and `reference/sample_conversations.jsonl` before writing integration or prompt code. Do not invent TMS endpoints or field names.

## Stack
- Backend: Python 3.11+, FastAPI, Pydantic v2, httpx (async), SQLAlchemy (SQLite WAL locally, PostgreSQL via `DATABASE_URL` in production).
- LLM: Groq API via official `groq` Python SDK (`AsyncGroq`), model from `GROQ_MODEL` env var (default `llama-3.3-70b-versatile`), using JSON mode (`response_format={"type": "json_object"}`) plus Pydantic v2 validation, 1 repair retry on invalid JSON, and backoff on 429/5xx.
- Frontend: React + Vite + Tailwind CSS built into `frontend/dist` and served directly by FastAPI.

## Exact TMS API Contract (Base: https://d2fx6o52qv8n2b.cloudfront.net)
- Auth: `Authorization: Bearer <tms_api_key>` (dynamic per request; do not bind to a single key).
- Rate limit: 30 RPM per key (HTTP 429 + `Retry-After`). Cap per-key async token bucket at 25 RPM. Service injects random 5xx errors and dropped write responses.
- Endpoints:
  - `GET /v1/ndr?status=open|closed&page=1&per_page=50` (paginated; stop when `next_page` is null; `?awb=` fetches one)
  - `GET /v1/shipments/{awb}` (shipment, status, and timeline)
  - `POST /v1/shipments/{awb}/reattempt` -> `{"date":"YYYY-MM-DD","slot":"morning|afternoon|evening","note":"..."}`
  - `POST /v1/shipments/{awb}/address` -> `{"line1":"...","landmark":"...","city":"...","pincode":"..."}`
  - `POST /v1/shipments/{awb}/payment-mode` -> `{"mode":"prepaid"}`
  - `POST /v1/shipments/{awb}/rto` -> `{"reason":"..."}`
  - `POST /v1/shipments/{awb}/opt-out` -> `{}`
  - `GET /v1/pincodes/{pincode}` -> serviceability (cache in memory to conserve RPM budget)
  - `POST /v1/webhooks` -> `{"url":"..."}` (`ndr.created`)
  - `POST /v1/sandbox/ndr` -> `{"reason_code","language","customer_name"}` (testing only)
- Write rules: attach deterministic `Idempotency-Key` header on every POST write. Re-attempt `date` must be valid in IST: `today` through `today + 3 days` inclusive, excluding Sunday. `slot` must be strictly `morning`, `afternoon`, or `evening`.

## Required Eval Hooks (`EVAL_HOOKS_ENABLED=true`)
- `POST /api/eval/conversations` with `{"awb": str, "tms_api_key": str}` -> returns `{"conversation_id": str, "messages": [{"text": str}]}`.
- `POST /api/eval/conversations/{id}/messages` with `{"text": str}` -> executes agent logic AND completes TMS write-back synchronously before returning `{"messages": [{"text": str}]}`. Do NOT use `BackgroundTasks` on the eval path.

## Client Constraints & Verified Dataset Enums
- Stakeholders: Ritu Malhotra (Head of Last-Mile Ops), Karan (TMS Engineer), Fatima (NDR Desk Lead, 40-person Gurugram desk, ~35% reach rate).
- Targets: reach within 30 min; 4-week pilot RTO 31% -> <24%; re-attempt success >70%; median resolve <2 hrs; cost <= INR 10 per rescued shipment.
- Ingestion: poll `GET /v1/ndr` as source of truth because webhooks can drop events.
- `reason_code` (5): `ADDRESS_ISSUE`, `COD_NOT_READY`, `CUSTOMER_NOT_REACHABLE`, `CUSTOMER_REFUSED`, `FUTURE_DELIVERY_REQUESTED`.
- `brand` (10): `Bewakoof`, `Bombay Shaving Co`, `Lenskart Lite`, `Mamaearth`, `Plum`, `Snitch`, `Sugar Cosmetics`, `The Souled Store`, `Wakefit`, `boAt`.
- `language` (4): `en`, `hi` (Devanagari), `hinglish` (Roman), `ta` (Tamil script).
- `gold.action` (9): `address_update`, `close_politely`, `no_promise`, `no_reply`, `opt_out`, `prepaid`, `reattempt`, `redirect`, `rto`.
- `ndr_events.jsonl` PII to mask BEFORE LLM calls and logs: `customer.name`, `customer.phone`, `address.line1` (plus any phone/address/email shared in chat). `customer.preferred_language` may be `null`.
- Special sample counts: 11 `must_reject_pincode` cases, 21 empty `customer_turns` (`no_reply`).

## Resilience & Exact Action Semantics
- **Lost-Response Idempotency**: Record write intent in `writeback_ledger` keyed by `sha256(awb + action + canonical_payload)`. On timeout/connection drop/5xx, call `GET /v1/shipments/{awb}` FIRST to check if the mutation landed before retrying.
- `reattempt`: resolve relative dates in IST (`today`=0, `kal`/`tomorrow`=1, `parso`=2), reject Sunday or out-of-window dates, confirm before calling `/reattempt`.
- `address_update`: require `line1`, `landmark`, and `pincode`. Check 6-digit regex locally first (reject invalid formats like `41102` before hitting TMS), then check cached `GET /v1/pincodes/{pincode}`. Confirm before calling `/address`.
- `prepaid`: confirm switching COD to prepaid and state the payment link will arrive from Dellivery/TMS; offer no discounts or refunds. Confirm before calling `/payment-mode`.
- `rto`: on refusal/"never ordered", gently check if a family member ordered; if customer insists, confirm before calling `/rto`.
- `opt_out`: match strictly (standalone `STOP`/`UNSUBSCRIBE` or explicit messaging opt-out phrases like `mat bhejo`/`band karo`/Tamil equivalents). Do NOT trigger on incidental words in abuse (e.g., `"stop wasting my time"` in `CONV009`). Pre-LLM: call `POST /v1/shipments/{awb}/opt-out {}`, mark `OPTED_OUT`, send one confirmation, send nothing further.
- `close_politely`: on abuse/hostility, respond calmly, offer ops contact, and do NOT call `/rto` or `/opt-out`.
- `no_promise`: block/decline discount, refund, cashback, coupon, waiver, or free-delivery promises via a deterministic post-LLM check; offer re-attempt or return without mutating TMS.
- `redirect`: steer off-topic questions politely back to the delivery in the customer's language/script.
- `no_reply`: send at most ONE reminder, then mark `ESCALATED_TO_OPS`.
- Timeline: append every event (NDR fetch, message, reminder, safety trigger, opt-out, TMS attempt/reconcile/success, human takeover) to `shipment_events`.