# Dellivery NDR Rescue — Architecture

## System architecture

```mermaid
flowchart LR
    TMS["Dellivery TMS Sandbox"]
    Poll["Polling Worker / Ops Sync"]
    Webhook["Optional ndr.created Webhook"]
    Client["Async TMS Client\n25 RPM/key token bucket\n429 / 5xx backoff\nIdempotency ledger"]
    DB[("SQLAlchemy Data Store\nSQLite WAL / PostgreSQL")]
    Safety["Deterministic Safety Gates\nPII mask, opt-out, promise block, pincode pre-check"]
    Agent["Groq JSON FSM Agent\nINITIATED → CONFIRMING → terminal states"]
    Groq["Groq API\nllama-3.3-70b-versatile"]
    Channels["Channels\nWhatsApp-style Web Adapter / Browser Voice Fallback"]
    Ops["React Ops Console\nKPIs, queue, timeline, takeover, overrides"]

    TMS -->|Paginated GET /v1/ndr| Poll
    TMS -->|Optional webhook| Webhook
    Poll --> Client
    Webhook --> Poll
    Client -->|GET /shipments, writes| TMS
    Client --> DB
    Poll --> DB
    Ops -->|Eval & ops REST APIs| Agent
    Channels -->|Customer turns| Safety
    Safety -->|Masked prompt| Groq
    Groq -->|Validated JSON| Safety
    Safety -->|Reply / confirmation / action| Channels
    Safety -->|Confirmed mutation| Client
    Agent --> Safety
    Agent --> DB
    Ops --> DB
    DB --> Ops
```

The TMS polling feed is the source of truth. The optional webhook is advisory and can be lost. Every TMS key has an independent 25-RPM token bucket. The ledger prevents repeated writes, and the deterministic safety layer runs outside model output for opt-out, prohibited promises, PII, script matching, and pincode validation.

## Read-before-retry reconciliation sequence

```mermaid
sequenceDiagram
    participant Agent as FSM / Ops Action
    participant TMS as TMS Client
    participant Ledger as Writeback Ledger
    participant API as TMS API

    Agent->>TMS: schedule_reattempt/update_address/etc.
    TMS->>Ledger: SHA256(awb + action + canonical payload)
    alt Ledger already applied
        Ledger-->>TMS: applied response
        TMS-->>Agent: Reuse result; do not resend
    else Ledger pending or missing
        TMS->>Ledger: Record intent pending
        TMS->>API: POST with Idempotency-Key
        API-->>TMS: Timeout / connection drop / 5xx
        Note over TMS: Do not immediately retry mutation
        TMS->>API: GET /v1/shipments/{awb}
        API-->>TMS: Shipment timeline/state
        alt Shipment reflects requested mutation
            TMS->>Ledger: Mark applied
            TMS->>TMS: Append TMS_RECONCILED event
            TMS-->>Agent: Mutation confirmed
        else Shipment does not reflect mutation
            TMS->>Ledger: Retry remains pending
            TMS->>API: Retry with same Idempotency-Key + backoff
            API-->>TMS: Success or bounded failure
            TMS->>Ledger: Mark applied only after success/reconcile
        end
    end
```

The canonical key is `sha256(awb + action + canonical_payload)`. `Idempotency-Key` is the same key on the TMS POST. Reconciliation GET happens before retry, including after 5xx or transport loss. This closes the double-booking race instead of assuming every dropped response means no mutation occurred.

## Database data model

```mermaid
erDiagram
    CONVERSATIONS ||--o{ MESSAGES : "has"
    CONVERSATIONS ||--o{ SHIPMENT_EVENTS : "has"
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
        int conversation_id FK "nullable"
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

Relationships:

- `conversations.id` → `messages.conversation_id` (one-to-many, cascading delete).
- `conversations.id` → `shipment_events.conversation_id` (one-to-many; nullable for system events).
- `conversations.awb` and `writeback_ledger.awb` are related operationally but not enforced by a foreign key because they come from the external TMS.
- `brand_configs.brand` is unique. Its JSON stores tone, allowed actions, supported languages, maximum reschedule days, and prepaid-switch policy.
- `ops_users` is provisioned for operator identity. The demo console additionally supports a signed, environment-backed demo cookie for incognito evaluation.

### Column details

- **conversations**: FSM state, one pending confirmation payload, NDR metadata, brand/reason/language defaults, reminder count, and UI takeover context.
- **messages**: customer, assistant, or ops text plus Groq prompt/completion token counts for unit-economics reporting.
- **shipment_events**: chronological TMS fetches, messages, reminders, safety triggers, reconcile/success events, and human takeover records.
- **writeback_ledger**: durable intent and final mutation status keyed by a deterministic idempotency key.
- **brand_configs**: per-brand voice and allowed-action policy.
- **ops_users**: operator account metadata for future database-backed access control.

## Engineering trade-offs

### Explicit FSM vs. autonomous ReAct

The customer rescue path uses a visible finite-state machine (initiated, awaiting customer, collecting details, confirming outcome, terminal states, escalation, and takeover). This is intentionally more constrained than an autonomous ReAct loop. It provides predictable confirmation boundaries, makes TMS write eligibility auditable, and lets operators pause AI immediately. The trade-off is less conversational flexibility; the Groq model extracts structured fields and draft replies, while Python owns state transitions and writes.

### WhatsApp web adapter vs. Meta WABA

The MVP ships a WhatsApp-style web simulator and API, avoiding Meta app review and WABA approval latency. It proves the conversation and event contract quickly. The trade-off is that a browser adapter is not a production outbound WhatsApp channel. A real WABA integration would need webhook verification, provider credentials, template approvals, delivery receipts, opt-out handling, and consent policy outside this MVP.

### Groq JSON mode with deterministic safety gates

Groq JSON mode plus Pydantic v2 validation provides structured intent and fields. A repair retry handles malformed model output, and exponential backoff handles Groq 429/5xx responses. Deterministic pre/post filters are the authority for PII masking, opt-out, prohibited promises, and script shape. The trade-off is that the model can still be semantically wrong, so actions are validated, confirmed, and scoped in Python rather than executed directly from model text.

### Local pincode pre-check plus cached TMS lookup

A local six-digit/Indian-format check rejects malformed values without consuming API budget. Valid values go to `check_pincode`, which caches serviceability briefly in memory to conserve RPM. The trade-off is cache staleness and process-local memory. Production can use a shared cache or database-backed serviceability cache, while the local fallback remains useful for offline evaluation.

### SQLite WAL vs. PostgreSQL

SQLite WAL is the simplest local/demo mode and is set via `DATABASE_URL=sqlite:///./dellivery.db`. PostgreSQL is selected through `DATABASE_URL=postgresql://...` (the app converts this to SQLAlchemy's psycopg driver form). The trade-off is that SQLite is not suitable for horizontally scaled production sessions. PostgreSQL preserves concurrent writes and durable shared state, while SQLAlchemy keeps the repository portable.

### Human takeover and terminal states

Human takeover is represented in conversation state and context, with a timeline event. It pauses the normal AI turn path and allows manual replies and TMS overrides. The trade-off is that takeover state must stay consistent across processes; a database-backed status/context is therefore the source of truth rather than browser-only state.

## Production deployment notes

- Set a strong `OPS_SESSION_SECRET` and long-lived secret storage.
- Use a persistent PostgreSQL `DATABASE_URL`; do not use ephemeral SQLite for a scaled deployment.
- Set `DEFAULT_TMS_API_KEY` and `GROQ_API_KEY` at runtime, never in source or the container image.
- Run the container behind HTTPS and set `PORT` to the platform-injected value.
- Add a shared cache for pincode/serviceability and token-bucket state if multiple API replicas are added.
- Replace the browser voice fallback with a real telephony provider when voice is productionized.
