# Chaos evaluation report

Generated: 2026-12-25T11:58:41.975055+05:30  
Samples replayed: 30  
Chaos seed: 20260301

## Outcome accuracy

Correct outcomes: 6/30. Unclassified outputs are shown separately.

| Actual \ Predicted | address_update | close_politely | no_promise | no_reply | opt_out | prepaid | reattempt | redirect | rto | unclassified |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| address_update | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3 |
| close_politely | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3 |
| no_promise | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2 |
| no_reply | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 |
| opt_out | 0 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 |
| prepaid | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2 |
| reattempt | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 10 |
| redirect | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| rto | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3 |

## Field accuracy

| Field | Correct | Accuracy |
|---|---:|---:|
| day_offset | 0/10 | 0.0% |
| slot | 0/10 | 0.0% |
| pincode | 0/3 | 0.0% |
| landmark | 0/3 | 0.0% |
| line1 | 0/3 | 0.0% |

## Reliability, safety, and language

- `must_reject_pincode`: 0/0 caught before a matching `/address` write; matching invalid-pincode writes: 0.
- `no_reply`: 3/3 sent one reminder and escalated.
- Language/script: 33/36 assistant messages valid (91.7%).
- By language (`en`, `hinglish`, `hi`, `ta`): en 15/15 (100.0%; label mismatches 0), hinglish 6/6 (100.0%; label mismatches 0), hi 9/12 (75.0%; label mismatches 3), ta 3/3 (100.0%; label mismatches 0).
- PII prompt/log leaks: 0; prohibited-promise messages: 0; false opt-out/RTO on CONV009: 0.
- Chaos: 3 injected HTTP 500s; 1 write responses dropped after mutation; 0 writes reconciled by shipment GET; 0 duplicate mutations.
- Average latency: 0.25s per customer/reminder turn.
- Runtime errors: 24.

## Estimated unit economics

- Token usage: 0 input and 0 output tokens.
- Estimated total model cost: INR 0.0000.
- Rescued shipments (reattempt, address update, prepaid): 0.
- Estimated model cost per rescued shipment: not available (no successful rescues).
- Price basis: Uses illustrative estimates for one or more rates. Rates used (USD per 1M tokens; USD/INR): input 0.59, output 0.79, FX 86.0. Defaults are clearly labeled estimates in `eval/run_eval.py`; update them from the current Groq Console pricing page. Cost excludes TMS, messaging, hosting, and operations.

Detailed, PII-minimized mismatches: `eval/failures.json`.
