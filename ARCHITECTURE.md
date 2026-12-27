# Architecture — Dellivery NDR Rescue

I designed the system around one core rule: **the LLM interprets language and drafts replies, while deterministic Python code owns state transitions, safety gates, and every TMS write.**

---

## System overview

```mermaid
flowchart LR
    TMS["Dellivery TMS Sandbox"]
    Poll["Ops Sync / Polling"]
    Webhook["Optional ndr.created Webhook"]
    Client["Async TMS Client\n25 RPM/key token bucket\nIdempotency ledger"]
    DB[("SQLAlchemy DB\nSQLite WAL / PostgreSQL")]
    Safety["Safety Gates\nPII mask, opt-out, promise block, pincode check"]
    Agent["FSM Agent\nINITIATED to CONFIRMING to terminal"]
    Groq["Groq API\nopenai/gpt-oss-120b"]
    Channels["WhatsApp Simulator / Voice Fallback"]
    Ops["Dispatch Studio UI\nOps Console & Brand Policies"]

    TMS -->|Paginated GET /v1/ndr| Poll
    TMS -->|Optional hint| Webhook
    Poll --> Client
    Webhook --> Poll
    Client -->|GET /shipments & writes| TMS
    Client --> DB
    Poll --> DB
    Ops -->|REST APIs| Agent
    Channels -->|Customer turn| Safety
    Safety -->|Masked prompt| Groq
    Groq -->|Validated JSON| Safety
    Safety -->|Reply or confirm| Channels
    Safety -->|Confirmed action| Client
    Agent --> Safety
    Agent --> DB
    Ops --> DB
    DB --> Ops
```

Polling (`GET /v1/ndr`) is the source of truth because webhooks can be dropped or replayed out of order. Every TMS API key gets its own 25 RPM token bucket so tenants can't starve each other.

---

## Read-before-retry reconciliation

The trickiest failure mode with delivery mutations is a **dropped response after the TMS actually committed the write**. Blindly retrying creates duplicate reschedules or conflicting actions.

To avoid that, every mutation hashes its canonical payload (`sha256(awb + action + canonical_payload)`), persists a `pending` row in `writeback_ledger`, and sends the same hash as `Idempotency-Key`. On timeout, disconnect, or `5xx`, the client **reads the shipment first** before deciding whether to retry.

```mermaid
sequenceDiagram
    participant Agent as FSM / Ops Action
    participant TMS as TMS Client
    participant Ledger as Writeback Ledger
    participant API as TMS API

    Agent->>TMS: schedule_reattempt / update_address / etc.
    TMS->>Ledger: Lookup sha256(awb + action + canonical_payload)
    alt Already applied in ledger
        Ledger-->>TMS: Cached applied response
        TMS-->>Agent: Reuse result without resending
    else Pending or missing
        TMS->>Ledger: Save intent as pending
        TMS->>API: POST mutation with Idempotency-Key
        API-->>TMS: Timeout / drop / 5xx
        Note over TMS: Never blindly retry a write
        TMS->>API: GET /v1/shipments/{awb}
        API-->>TMS: Current shipment state
        alt State already reflects mutation
            TMS->>Ledger: Mark applied
            TMS->>TMS: Log TMS_RECONCILED event
            TMS-->>Agent: Confirmed
        else State does not reflect mutation
            TMS->>Ledger: Keep pending
            TMS->>API: Retry with same Idempotency-Key + backoff
            API-->>TMS: Success or bounded error
            TMS->>Ledger: Mark applied only on success or reconcile
        end
    end
```

---

## Data model

```mermaid
erDiagram
    CONVERSATIONS ||--o{ MESSAGES : has
    CONVERSATIONS ||--o{ SHIPMENT_EVENTS : has

    CONVERSATIONS {
        int id PK
        string awb
        string ndr_id
        string brand
        string reason_code
        string language
        string status
        JSON pending_action
        JSON context
        int reminder_count
        datetime created_at
        datetime updated_at
    }

    MESSAGES {
        int id PK
        int conversation_id FK
        string role
        text text
        int prompt_tokens
        int completion_tokens
        datetime created_at
    }

    SHIPMENT_EVENTS {
        int id PK
        string awb
        int conversation_id FK
        string event_type
        JSON details
        datetime created_at
    }

    WRITEBACK_LEDGER {
        int id PK
        string idempotency_key UK
        string awb
        string action
        JSON canonical_payload
        string status
        JSON response
        datetime created_at
        datetime updated_at
    }

    BRAND_CONFIGS {
        int id PK
        string brand UK
        JSON config
        boolean active
        datetime created_at
        datetime updated_at
    }

    OPS_USERS {
        int id PK
        string username UK
        string display_name
        string password_hash
        string role
        boolean active
        datetime created_at
    }
```

- **`conversations`** holds the current FSM state, any pending confirmation payload, NDR metadata, reminder count, and human-takeover flags.
- **`messages`** stores customer, AI, and ops turns along with Groq token counts for unit-economics reporting.
- **`shipment_events`** provides an append-only audit trail (TMS reads, reminders, safety triggers, reconciliations, takeovers).
- **`writeback_ledger`** tracks mutation intent and final applied state; it links to conversations by `awb` (not a strict FK) because AWBs originate in the external TMS.
- **`brand_configs`** stores per-brand tone, allowed actions, supported languages, reschedule window, and prepaid policy.
- **`ops_users`** is provisioned for DB-backed operator accounts; demo reviews currently use a signed cookie backed by `OPS_SESSION_SECRET`.

---

## Key trade-offs

### 1. Explicit FSM instead of an autonomous tool-calling agent
I chose a visible state machine (`INITIATED` → `AWAITING_CUSTOMER` → `COLLECTING_DETAILS` → `CONFIRMING_OUTCOME` → terminal / escalation / `HUMAN_TAKEOVER`) over an open-ended ReAct loop. It's slightly less flexible in freeform chat, but it makes confirmation boundaries explicit, stops unauthorized writes, and lets an operator pause the AI at any moment.

### 2. Groq JSON extraction + deterministic gates outside the model
Prompts are sent with PII masked, and responses must pass strict JSON + Pydantic validation (`TurnExtraction`), with one repair retry and bounded backoff on `429`/`5xx`. Opt-out detection, prohibited-promise blocking, and script checks run deterministically in Python so model slips can't leak PII or promise discounts/refunds.

### 3. Local pincode pre-check + in-memory cache
Bad pincodes are rejected locally before touching the TMS API, saving RPM budget. Valid pincodes go through `check_pincode` with a short in-memory cache. The trade-off is that cache and token buckets are process-local—moving to Redis would be the first step for multi-replica scaling.

### 4. Web simulator & browser voice fallback vs. Meta WABA / telephony
The simulator and Web Speech modal prove the full conversation and write-back contract without waiting on Meta template approvals or telephony carrier setup. Swapping in production webhooks later only touches the channel adapter layer, not the FSM or TMS client.

### 5. SQLite WAL locally, PostgreSQL in production
SQLite WAL keeps local setup zero-config. `normalize_database_url()` automatically rewrites `postgres://` and `postgresql://` to `postgresql+psycopg://` (with `pool_pre_ping=True`) and remaps relative SQLite paths to `/tmp` when `VERCEL=1` because serverless deployments are read-only outside `/tmp`.

### 6. Vercel multi-service layout
[vercel.json](./vercel.json) runs the FastAPI backend (`root: "."` via [api/index.py](./api/index.py)) and Vite frontend (`root: "frontend"`) as two services under one domain with path rewrites (`/api/(.*)` and `/health` → `backend`, `/(.*)` → `frontend`). Keeping the backend root at `.` lets all `from backend.*` imports resolve identically locally, in Docker, and on Vercel.

---

## Production hardening checklist

- Use a persistent PostgreSQL `DATABASE_URL` instead of ephemeral `/tmp` SQLite on serverless.
- Set a strong random `OPS_SESSION_SECRET` (required for consistent signed cookies across instances).
- Move pincode cache, token-bucket state, and eval session API keys into a shared store (Redis/Postgres) if running multiple replicas.
- Swap the browser voice fallback and WhatsApp simulator for real telephony and Meta WABA webhooks with signature verification.
- Keep `DEFAULT_TMS_API_KEY` and `GROQ_API_KEY` strictly in runtime secrets, never in source control or images.
