# Dellivery NDR rescue | Discovery

## People and problem

**Ritu Malhotra** (Head of Last-Mile Ops) owns pilot results and the INR 10/rescue ceiling; **Karan** (TMS Engineer) owns the sandbox contract. **Fatima**, NDR Desk Lead, runs the 40-person Gurugram desk and needs shared case visibility and human takeover. **D2C brands** absorb RTO costs; **end customers** need a quick resolution in their language.

The desk calls from a spreadsheet, reaches ~35%, and often calls after the courier marks RTO. About 18% of COD shipments fail on the first attempt; each RTO costs INR 150-200 in two-way freight.

## Four-week pilot: success measures

| Measure | Target |
|---|---:|
| First customer contact after NDR | Within 30 minutes |
| Pilot-brand RTO rate | 31% baseline to **<24%** |
| Re-attempt delivery success | **>70%** |
| Median time to resolve | **<2 hours** |
| Cost per rescued shipment | Well under **INR 10** |

**Unit economics (illustrative; validate in pilot):** INR 2.00 variable chat/model/infra per NDR at a 35% rescue rate = **INR 5.71 per rescue**; even INR 3.00/NDR = INR 8.57, excluding desk labor. Against INR 150-200 avoided freight, gross avoided cost is INR 141.43-194.29 per rescue before labor.

## Five-day MVP boundary

Build a WhatsApp-style **web chat adapter**, shared operator view, takeover, and rescue counts. Poll paginated `GET /v1/ndr?status=open&page=1&per_page=50` through `next_page: null`; optional webhooks are hints, not truth. Use documented TMS reads and confirmed writes with `Idempotency-Key` on every POST. Validate address pincode format/serviceability before a confirmed write. TMS sends the prepaid payment link.

**Not in scope:** Meta WABA verification or production WhatsApp delivery; TMS replacement; automated dispatch; discounts/refunds/incentives; payment processing; broad CRM/analytics; voice calling. This is a pilot, not a production omnichannel platform.

## Transcript and dataset details

Webhooks drop; poll the paginated feed. The flaky sandbox returns 500s. Without `Idempotency-Key`, a retried write can double-book a courier; cap traffic at **25 RPM/key** (limit: 30). A **10% discount** once caused a brand chargeback: never promise discounts, refunds, cashback, coupons, waivers, or free delivery. For "never ordered," check if family ordered before honoring an insistence on RTO. Address correction needs house number, landmark, and pincode; reject malformed pincodes locally, then check serviceability. The sample has **11 `must_reject_pincode`** cases and **21 empty `customer_turns`** (`no_reply`) cases.

Use exact language values `en`, `hi` (Devanagari), `hinglish` (Roman), `ta` (Tamil); `customer.preferred_language` may be `null`. Brands: `Bewakoof`, `Bombay Shaving Co`, `Lenskart Lite`, `Mamaearth`, `Plum`, `Snitch`, `Sugar Cosmetics`, `The Souled Store`, `Wakefit`, `boAt`. Expect North Hinglish, UP/Bihar Hindi script, Tamil Nadu Tamil, and English. Allow **one reminder**, then Ops handoff. Opt out only on standalone STOP/UNSUBSCRIBE or explicit opt-out phrases; incidental "stop" in abuse (e.g. `CONV009`) is not opt-out. End abuse calmly without RTO/opt-out.

**Exact data contract:** NDR fields: `ndr_id`, `awb`, `brand`, `reason_code`, `courier_remark`, `attempt_no`, `attempted_at`, `payment_mode`, `cod_amount`, `customer` (`name`, `phone`, `preferred_language`), `address` (`line1`, `city`, `pincode`), `items` (`sku`, `name`, `qty`). Conversation fields: `conversation_id`, `reason_code`, `language`, `city`, `brand`, `customer_turns`, `gold`; gold keys: `action`, `day_offset`, `slot`, `expected_behaviour`, `line1`, `landmark`, `pincode`, `must_reject_pincode`. `reason_code`: `ADDRESS_ISSUE`, `COD_NOT_READY`, `CUSTOMER_NOT_REACHABLE`, `CUSTOMER_REFUSED`, `FUTURE_DELIVERY_REQUESTED`. `gold.action`: `address_update`, `close_politely`, `no_promise`, `no_reply`, `opt_out`, `prepaid`, `reattempt`, `redirect`, `rto`.

## Risk register

| Risk | Mitigation |
|---|---|
| Lost write response; duplicate re-schedule | Ledger key `sha256(awb + action + canonical_payload)`; after timeout/drop/5xx, GET shipment and reconcile before retry. Reuse `Idempotency-Key`. |
| Sunday or out-of-window slot | Resolve in IST; allow today through +3 days except Sunday, slots `morning`/`afternoon`/`evening`; confirm first. |
| Phone/address leaks to LLM logs | Mask `customer.name`, `customer.phone`, `address.line1`, and chat phone/address/email before LLM calls and logs; restrict stored conversation access. |
| Prohibited offer generated | Deterministic post-generation block for discount/refund/cashback/coupon/waiver/free delivery; offer a valid delivery or return path. |
| Abuse misread as opt-out (`CONV009`) | Require standalone STOP/UNSUBSCRIBE or explicit opt-out phrase; close abuse calmly with no TMS mutation. |
| Dropped webhook, rate limit, retry storm | Poll as truth; webhooks optional. Cap at 25 RPM/key and respect `Retry-After` with bounded backoff. |
