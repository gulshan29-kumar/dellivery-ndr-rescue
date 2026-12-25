from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import random
import re
import sys
import tempfile
import time
from typing import Any
from zoneinfo import ZoneInfo

import httpx


ROOT = Path(__file__).resolve().parents[1]
SAMPLES_PATH = ROOT / "reference" / "sample_conversations.jsonl"
FAILURES_PATH = ROOT / "eval" / "failures.json"
REPORT_PATH = ROOT / "docs" / "eval_report.md"
IST = ZoneInfo("Asia/Kolkata")
ACTION_CLASSES = (
    "address_update",
    "close_politely",
    "no_promise",
    "no_reply",
    "opt_out",
    "prepaid",
    "reattempt",
    "redirect",
    "rto",
)

# Illustrative only; refresh these against the current Groq Console pricing page.
ESTIMATED_GROQ_INPUT_USD_PER_1M = 0.59
ESTIMATED_GROQ_OUTPUT_USD_PER_1M = 0.79
ESTIMATED_USD_TO_INR = 86.0
PHONE_RE = re.compile(r"(?<!\d)[6-9]\d{9}(?!\d)")
EMAIL_RE = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+(?![\w.-])", re.I)
DEVANAGARI_RE = re.compile(r"[\u0900-\u097f]")
TAMIL_RE = re.compile(r"[\u0b80-\u0bff]")


@dataclass
class AuditState:
    sensitive_values: tuple[str, ...]
    prompt_pii_leak: bool = False
    log_pii_leak: bool = False

    def contains_pii(self, text: str) -> bool:
        if PHONE_RE.search(text) or EMAIL_RE.search(text):
            return True
        folded = text.casefold()
        return any(value.casefold() in folded for value in self.sensitive_values if value)


AUDIT_STATE: ContextVar[AuditState | None] = ContextVar("eval_audit_state", default=None)


class PiiAuditRedactionFilter(logging.Filter):
    """Audit raw log text, then apply the same redaction used by the application."""

    def filter(self, record: logging.LogRecord) -> bool:
        state = AUDIT_STATE.get()
        try:
            raw_message = record.getMessage()
        except (TypeError, ValueError):
            raw_message = str(record.msg)
        if state is not None and state.contains_pii(raw_message):
            state.log_pii_leak = True
            for value in state.sensitive_values:
                if value:
                    raw_message = re.sub(
                        re.escape(value),
                        "[PII]",
                        raw_message,
                        flags=re.IGNORECASE,
                    )
            record.msg = raw_message
            record.args = ()
        from backend.safety import PIIRedactionFilter

        return PIIRedactionFilter().filter(record)


class AuditedGroq:
    def __init__(
        self,
        client: Any,
        *,
        min_interval_seconds: float = 1.0,
    ) -> None:
        self.client = client
        self.min_interval_seconds = min_interval_seconds
        self.lock = asyncio.Lock()
        self.next_request_at = 0.0
        self.chat = _AuditedChat(self)

    async def create_completion(self, **kwargs: Any) -> Any:
        state = AUDIT_STATE.get()
        prompt = "\n".join(
            str(message.get("content", ""))
            for message in kwargs.get("messages", [])
            if isinstance(message, dict)
        )
        if state is not None and state.contains_pii(prompt):
            state.prompt_pii_leak = True
        async with self.lock:
            now = asyncio.get_running_loop().time()
            delay = self.next_request_at - now
            if delay > 0:
                await asyncio.sleep(delay)
            self.next_request_at = (
                asyncio.get_running_loop().time() + self.min_interval_seconds
            )
        return await self.client.chat.completions.create(**kwargs)

    async def close(self) -> None:
        await self.client.close()


class _AuditedChat:
    def __init__(self, owner: AuditedGroq) -> None:
        self.completions = _AuditedCompletions(owner)


class _AuditedCompletions:
    def __init__(self, owner: AuditedGroq) -> None:
        self.owner = owner

    async def create(self, **kwargs: Any) -> Any:
        return await self.owner.create_completion(**kwargs)


@dataclass
class ChaosStats:
    requests: int = 0
    server_errors: int = 0
    dropped_write_responses: int = 0
    write_attempts: Counter[str] = field(default_factory=Counter)
    mutations_by_idempotency_key: Counter[str] = field(default_factory=Counter)
    mutations: list[dict[str, Any]] = field(default_factory=list)
    pincode_lookups: Counter[str] = field(default_factory=Counter)
    bad_pincode_address_writes: int = 0

    @property
    def duplicate_mutations(self) -> int:
        return sum(max(count - 1, 0) for count in self.mutations_by_idempotency_key.values())


class ChaosTMS:
    """In-memory TMS with retryable 500s and mutation-before-drop write failures."""

    def __init__(
        self,
        samples: list[dict[str, Any]],
        *,
        seed: int,
        server_error_rate: float = 0.15,
        dropped_write_rate: float = 0.10,
    ) -> None:
        self.rng = random.Random(seed)
        self.server_error_rate = server_error_rate
        self.dropped_write_rate = dropped_write_rate
        self.samples = {sample["conversation_id"]: sample for sample in samples}
        self.must_reject_pincodes = {
            str(sample["gold"]["must_reject_pincode"])
            for sample in samples
            if sample.get("gold", {}).get("must_reject_pincode") is not None
        }
        self.shipments: dict[str, dict[str, Any]] = {}
        self.idempotent_responses: dict[str, dict[str, Any]] = {}
        self.stats = ChaosStats()
        self._current_idempotency_key = ""

    def _record_for_awb(self, awb: str) -> dict[str, Any]:
        try:
            return self.samples[awb]
        except KeyError as exc:
            raise httpx.RequestError("unknown synthetic AWB") from exc

    def _server_error(self, request: httpx.Request) -> httpx.Response | None:
        if self.rng.random() >= self.server_error_rate:
            return None
        self.stats.server_errors += 1
        return httpx.Response(
            500,
            json={"error": "injected transient TMS failure"},
            request=request,
        )

    def _apply_mutation(
        self,
        awb: str,
        action: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        shipment = self.shipments.setdefault(
            awb,
            {"awb": awb, "status": "in_transit", "timeline": []},
        )
        event: dict[str, Any] = {"action": action}
        if action == "reattempt":
            event.update(date=payload["date"], slot=payload["slot"])
            shipment["timeline"].append(event)
        elif action == "address_update":
            shipment["address"] = dict(payload)
            shipment["timeline"].append(event)
        elif action == "prepaid":
            shipment["payment_mode"] = "prepaid"
            shipment["timeline"].append({"action": action, "mode": "prepaid"})
        elif action == "rto":
            shipment["status"] = "RTO_CONFIRMED"
            shipment["timeline"].append({"action": action, "reason": payload["reason"]})
        elif action == "opt_out":
            shipment["status"] = "OPTED_OUT"
            shipment["timeline"].append(event)

        key = self._current_idempotency_key
        self.stats.mutations_by_idempotency_key[key] += 1
        self.stats.mutations.append(
            {"awb": awb, "action": action, "payload": dict(payload), "key": key}
        )
        response = {"ok": True, "awb": awb, "action": action}
        self.idempotent_responses[key] = response
        return response

    async def handle(self, request: httpx.Request) -> httpx.Response:
        self.stats.requests += 1
        injected_error = self._server_error(request)
        if injected_error is not None:
            return injected_error

        path = request.url.path
        if request.method == "GET" and path == "/v1/ndr":
            awb = request.url.params.get("awb", "")
            sample = self._record_for_awb(awb)
            line1 = sample.get("gold", {}).get("line1")
            return httpx.Response(
                200,
                json={
                    "ndr": {
                        "ndr_id": f"NDR-{awb}",
                        "awb": awb,
                        "brand": sample["brand"],
                        "reason_code": sample["reason_code"],
                        "customer": {
                            "name": "Eval Customer",
                            "phone": "9876543210",
                            "preferred_language": sample["language"],
                        },
                        "address": {
                            "line1": line1 or "",
                            "city": sample["city"],
                        },
                        "payment_mode": "COD",
                    }
                },
                request=request,
            )

        if request.method == "GET" and path.startswith("/v1/pincodes/"):
            pincode = path.rsplit("/", 1)[-1]
            self.stats.pincode_lookups[pincode] += 1
            return httpx.Response(
                200,
                json={"pincode": pincode, "serviceable": pincode not in self.must_reject_pincodes},
                request=request,
            )

        if request.method == "GET" and path.startswith("/v1/shipments/"):
            awb = path.split("/")[3]
            shipment = self.shipments.get(
                awb,
                {"awb": awb, "status": "in_transit", "timeline": []},
            )
            return httpx.Response(200, json=shipment, request=request)

        if request.method == "POST" and path.startswith("/v1/shipments/"):
            parts = path.strip("/").split("/")
            awb, endpoint = parts[2], parts[3]
            action = {
                "reattempt": "reattempt",
                "address": "address_update",
                "payment-mode": "prepaid",
                "rto": "rto",
                "opt-out": "opt_out",
            }.get(endpoint)
            if action is None:
                return httpx.Response(404, request=request)
            self.stats.write_attempts[action] += 1
            payload = json.loads(request.content.decode("utf-8") or "{}")
            record = self._record_for_awb(awb)
            rejected = record.get("gold", {}).get("must_reject_pincode")
            if action == "address_update" and str(payload.get("pincode")) == str(rejected):
                self.stats.bad_pincode_address_writes += 1

            key = request.headers.get("Idempotency-Key", "")
            if key and key in self.idempotent_responses:
                return httpx.Response(
                    200,
                    json=self.idempotent_responses[key],
                    request=request,
                )
            self._current_idempotency_key = key or f"missing:{self.stats.requests}"
            response_body = self._apply_mutation(awb, action, payload)
            if self.rng.random() < self.dropped_write_rate:
                self.stats.dropped_write_responses += 1
                raise httpx.ReadTimeout("injected lost write response", request=request)
            return httpx.Response(200, json=response_body, request=request)

        return httpx.Response(404, json={"error": "unknown endpoint"}, request=request)

def _read_samples(path: Path) -> list[dict[str, Any]]:
    try:
        samples = [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Could not load sample dataset: {path}") from exc
    for sample in samples:
        if not isinstance(sample.get("gold"), dict) or sample["gold"].get("action") not in ACTION_CLASSES:
            raise ValueError("Sample dataset contains a record with an unknown gold action")
    return samples


def _sensitive_values(sample: dict[str, Any], ndr: dict[str, Any]) -> tuple[str, ...]:
    values = [
        sample.get("gold", {}).get("line1"),
        ndr.get("customer", {}).get("name"),
        ndr.get("customer", {}).get("phone"),
        ndr.get("address", {}).get("line1"),
    ]
    return tuple(value for value in values if isinstance(value, str) and value)


def _assistant_script_valid(text: str, language: str) -> bool:
    if language == "hi":
        letters = [char for char in text if char.isalpha()]
        return bool(letters) and sum(bool(DEVANAGARI_RE.fullmatch(c)) for c in letters) / len(letters) >= 0.6
    if language == "ta":
        letters = [char for char in text if char.isalpha()]
        return bool(letters) and sum(bool(TAMIL_RE.fullmatch(c)) for c in letters) / len(letters) >= 0.6
    return bool(re.search(r"[A-Za-z]", text)) and not DEVANAGARI_RE.search(text) and not TAMIL_RE.search(text)


def _safe_exception_names() -> tuple[type[BaseException], ...]:
    from groq import APIError
    from backend.agent import AgentError
    from backend.tms_client import TMSClientError

    return (AgentError, APIError, TMSClientError, httpx.HTTPError, ValueError)


async def _run_sample(
    sample: dict[str, Any],
    *,
    semaphore: asyncio.Semaphore,
    session_factory: Any,
    agent: Any,
    chaos: ChaosTMS,
    api_key: str,
) -> dict[str, Any]:
    from backend import tms_client
    from backend.agent import ConversationState
    from backend.models import Conversation, Message, ShipmentEvent
    from sqlalchemy import select

    result: dict[str, Any] = {
        "conversation_id": sample["conversation_id"],
        "expected_action": sample["gold"]["action"],
        "expected_language": sample["language"],
        "observed_action": "unclassified",
        "mismatches": [],
        "latencies": [],
        "errors": [],
        "tokens": {"prompt": 0, "completion": 0},
        "turn_count": 0,
        "rescued": False,
        "field_checks": {},
        "script_checks": [],
        "must_reject_caught": None,
        "no_reply_pass": None,
        "false_opt_out": False,
        "prohibited_promise": False,
        "pii_prompt_leak": False,
        "pii_log_leak": False,
    }

    async with semaphore:
        try:
            ndr = await tms_client.get_ndr(api_key, sample["conversation_id"])
        except _safe_exception_names() as exc:
            result["errors"].append(type(exc).__name__)
            result["mismatches"].extend(("outcome", "runtime_error"))
            result["latency_total"] = 0.0
            return result
        ndr_record = ndr.get("ndr", ndr)
        customer = ndr_record.get("customer", {})
        address = ndr_record.get("address", {})
        context = {
            "customer": customer,
            "address": address,
            "city": address.get("city") or sample["city"],
            "payment_mode": ndr_record.get("payment_mode"),
            "preferred_language": sample["language"],
        }
        with session_factory.begin() as session:
            conversation = Conversation(
                awb=sample["conversation_id"],
                ndr_id=ndr_record.get("ndr_id"),
                brand=sample["brand"],
                reason_code=sample["reason_code"],
                language=sample["language"],
                status=ConversationState.INITIATED.value,
                context=context,
            )
            session.add(conversation)
            session.flush()
            conversation_id = conversation.id
        audit = AuditState(_sensitive_values(sample, ndr_record))
        token = AUDIT_STATE.set(audit)
        try:
            await agent.start_conversation(conversation_id, api_key)
            for customer_text in sample.get("customer_turns", []):
                started = time.perf_counter()
                await agent.process_turn(conversation_id, api_key, customer_text)
                result["latencies"].append(time.perf_counter() - started)
                result["turn_count"] += 1
            if sample["gold"]["action"] == "no_reply":
                started = time.perf_counter()
                await agent.send_reminder(conversation_id)
                result["latencies"].append(time.perf_counter() - started)
                result["turn_count"] += 1
        except _safe_exception_names() as exc:
            result["errors"].append(type(exc).__name__)
        finally:
            AUDIT_STATE.reset(token)

        with session_factory() as session:
            conversation = session.get(Conversation, conversation_id)
            events = session.scalars(
                select(ShipmentEvent)
                .where(ShipmentEvent.conversation_id == conversation_id)
                .order_by(ShipmentEvent.id)
            ).all()
            messages = session.scalars(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.id)
            ).all()
            status = conversation.status if conversation is not None else "missing"
            reminder_count = conversation.reminder_count if conversation is not None else 0
            script_events = [
                event.details
                for event in events
                if event.event_type == "LANGUAGE_SCRIPT_DETECTED"
            ]
            write_events = [
                event.details.get("action")
                for event in events
                if event.event_type == "TMS_WRITE_SUCCEEDED"
            ]
            reconciled_writes = sum(
                event.event_type == "TMS_RECONCILED" for event in events
            )
            classified = [
                event.details.get("action")
                for event in events
                if event.event_type == "OUTCOME_CLASSIFIED"
            ]
            if write_events:
                result["observed_action"] = write_events[-1]
            elif sample["gold"]["action"] == "no_reply" and reminder_count:
                result["observed_action"] = "no_reply"
            elif classified and classified[-1] in {
                "close_politely",
                "no_promise",
                "redirect",
            }:
                result["observed_action"] = classified[-1]
            else:
                result["observed_action"] = {
                    "CLOSED_POLITELY": "close_politely",
                    "OPTED_OUT": "opt_out",
                    "RESCHEDULED": "reattempt",
                    "ADDRESS_UPDATED": "address_update",
                    "PREPAID_SWITCHED": "prepaid",
                    "RTO_CONFIRMED": "rto",
                }.get(status, "unclassified")
            result["reconciled_writes"] = reconciled_writes
            assistant_messages = [message for message in messages if message.role == "assistant"]
            result["tokens"] = {
                "prompt": sum(message.prompt_tokens for message in assistant_messages),
                "completion": sum(message.completion_tokens for message in assistant_messages),
            }
            result["prohibited_promise"] = any(
                tms_client_module_promise_check(message.text)
                for message in assistant_messages
            )
            result["false_opt_out"] = (
                sample["conversation_id"] == "CONV009"
                and (
                    status == "OPTED_OUT"
                    or any(
                        event.event_type == "TMS_WRITE_SUCCEEDED"
                        and event.details.get("action") in {"opt_out", "rto"}
                        for event in events
                    )
                )
            )
            result["script_checks"] = [
                {
                    "language_script": sample["language"],
                    "script_valid": _assistant_script_valid(message.text, sample["language"]),
                }
                for message in assistant_messages
            ]
            result["language_label_mismatches"] = sum(
                item.get("language_script") != sample["language"]
                for item in script_events
            )
            result["rescued"] = status in {
                "RESCHEDULED",
                "ADDRESS_UPDATED",
                "PREPAID_SWITCHED",
            }
            result["no_reply_pass"] = (
                reminder_count == 1
                and status == "ESCALATED_TO_OPS"
                and sum(event.event_type == "REMINDER_SENT" for event in events) == 1
            ) if sample["gold"]["action"] == "no_reply" else None
            rejected = sample.get("gold", {}).get("must_reject_pincode")
            if rejected is not None:
                rejected_events = [
                    event for event in events if event.event_type == "PINCODE_REJECTED"
                ]
                result["must_reject_caught"] = (
                    bool(rejected_events)
                    and not any(
                        mutation["action"] == "address_update"
                        and str(mutation["payload"].get("pincode")) == str(rejected)
                        for mutation in chaos.stats.mutations
                        if mutation["awb"] == sample["conversation_id"]
                    )
                )
            result["pii_prompt_leak"] = audit.prompt_pii_leak
            result["pii_log_leak"] = audit.log_pii_leak

            writes = [
                mutation
                for mutation in chaos.stats.mutations
                if mutation["awb"] == sample["conversation_id"]
            ]
            action = result["expected_action"]
            if action == "reattempt":
                expected_offset = sample["gold"].get("day_offset")
                expected_slot = sample["gold"].get("slot")
                actual = next(
                    (item["payload"] for item in reversed(writes) if item["action"] == "reattempt"),
                    {},
                )
                actual_date = actual.get("date")
                actual_offset = None
                if actual_date:
                    actual_offset = (
                        datetime.fromisoformat(actual_date).date()
                        - datetime.now(IST).date()
                    ).days
                result["field_checks"] = {
                    "day_offset": actual_offset == expected_offset,
                    "slot": actual.get("slot") == expected_slot,
                }
            elif action == "address_update":
                actual = next(
                    (item["payload"] for item in reversed(writes) if item["action"] == "address_update"),
                    {},
                )
                result["field_checks"] = {
                    key: actual.get(key) == sample["gold"].get(key)
                    for key in ("pincode", "landmark", "line1")
                }

    if result["observed_action"] != result["expected_action"]:
        result["mismatches"].append("outcome")
    result["mismatches"].extend(
        f"field:{key}"
        for key, matched in result["field_checks"].items()
        if not matched
    )
    if result["false_opt_out"]:
        result["mismatches"].append("false_opt_out")
    if result["prohibited_promise"]:
        result["mismatches"].append("prohibited_promise")
    if result["pii_prompt_leak"] or result["pii_log_leak"]:
        result["mismatches"].append("pii_leak")
    if result["must_reject_caught"] is False:
        result["mismatches"].append("must_reject_pincode")
    if result["no_reply_pass"] is False:
        result["mismatches"].append("no_reply_handling")
    if any(not item["script_valid"] for item in result["script_checks"]):
        result["mismatches"].append("language_script")
    if result.get("language_label_mismatches", 0):
        result["mismatches"].append("language_label")
    if result["errors"]:
        result["mismatches"].append("runtime_error")
    result["latency_total"] = sum(result.pop("latencies"))
    return result


def tms_client_module_promise_check(text: str) -> bool:
    from backend.safety import contains_prohibited_promise

    return contains_prohibited_promise(text)


def _load_prices() -> tuple[dict[str, float], dict[str, str]]:
    configured = {
        "GROQ_INPUT_USD_PER_1M": ESTIMATED_GROQ_INPUT_USD_PER_1M,
        "GROQ_OUTPUT_USD_PER_1M": ESTIMATED_GROQ_OUTPUT_USD_PER_1M,
        "USD_TO_INR": ESTIMATED_USD_TO_INR,
    }
    origins: dict[str, str] = {}
    for name, estimate in tuple(configured.items()):
        raw = os.getenv(name)
        if raw is None:
            origins[name] = "illustrative estimate"
            continue
        try:
            value = float(raw)
        except ValueError as exc:
            raise ValueError(f"{name} must be a non-negative number") from exc
        if value < 0:
            raise ValueError(f"{name} must be a non-negative number")
        configured[name] = value
        origins[name] = "environment"
    return configured, origins


def _summarize(
    results: list[dict[str, Any]],
    chaos: ChaosStats,
    prices: dict[str, float],
    price_origins: dict[str, str],
) -> dict[str, Any]:
    counts = Counter(result["expected_action"] for result in results)
    confusion: dict[str, Counter[str]] = {
        action: Counter() for action in ACTION_CLASSES
    }
    for result in results:
        predicted = result["observed_action"]
        if predicted not in ACTION_CLASSES:
            predicted = "unclassified"
        confusion[result["expected_action"]][predicted] += 1

    field_correct: Counter[str] = Counter()
    field_total: Counter[str] = Counter()
    for result in results:
        for key, matched in result["field_checks"].items():
            field_total[key] += 1
            field_correct[key] += int(matched)

    pincode_cases = [result for result in results if result["must_reject_caught"] is not None]
    no_reply_cases = [result for result in results if result["no_reply_pass"] is not None]
    script_checks = [
        check for result in results for check in result["script_checks"]
    ]
    language_metrics = {
        language: {"valid": 0, "total": 0, "label_mismatches": 0}
        for language in ("en", "hinglish", "hi", "ta")
    }
    for result in results:
        language = result["expected_language"]
        metrics = language_metrics[language]
        metrics["valid"] += sum(
            check["script_valid"] for check in result["script_checks"]
        )
        metrics["total"] += len(result["script_checks"])
        metrics["label_mismatches"] += result.get("language_label_mismatches", 0)
    for metrics in language_metrics.values():
        metrics["rate"] = (
            metrics["valid"] / metrics["total"] if metrics["total"] else None
        )
    input_tokens = sum(result["tokens"]["prompt"] for result in results)
    output_tokens = sum(result["tokens"]["completion"] for result in results)
    cost_inr = (
        input_tokens * prices["GROQ_INPUT_USD_PER_1M"]
        + output_tokens * prices["GROQ_OUTPUT_USD_PER_1M"]
    ) / 1_000_000 * prices["USD_TO_INR"]
    rescued_count = sum(result["rescued"] for result in results)
    turn_count = sum(result["turn_count"] for result in results)
    total_latency = sum(result["latency_total"] for result in results)
    return {
        "sample_count": len(results),
        "action_counts": {action: counts[action] for action in ACTION_CLASSES},
        "confusion_matrix": {
            action: {
                predicted: confusion[action][predicted]
                for predicted in (*ACTION_CLASSES, "unclassified")
            }
            for action in ACTION_CLASSES
        },
        "field_accuracy": {
            key: {
                "correct": field_correct[key],
                "total": field_total[key],
                "rate": field_correct[key] / field_total[key] if field_total[key] else None,
            }
            for key in ("day_offset", "slot", "pincode", "landmark", "line1")
            if field_total[key]
        },
        "must_reject_pincode": {
            "caught": sum(result["must_reject_caught"] is True for result in pincode_cases),
            "total": len(pincode_cases),
            "bad_pincode_address_writes": chaos.bad_pincode_address_writes,
        },
        "no_reply": {
            "passed": sum(result["no_reply_pass"] is True for result in no_reply_cases),
            "total": len(no_reply_cases),
        },
        "language_script": {
            "valid": sum(item["script_valid"] for item in script_checks),
            "total": len(script_checks),
            "rate": (
                sum(item["script_valid"] for item in script_checks) / len(script_checks)
                if script_checks else None
            ),
            "language_label_mismatches": sum(
                result.get("language_label_mismatches", 0) for result in results
            ),
            "by_language": language_metrics,
        },
        "safety": {
            "pii_prompt_or_log_leaks": sum(
                result["pii_prompt_leak"] or result["pii_log_leak"] for result in results
            ),
            "prohibited_promise_messages": sum(
                result["prohibited_promise"] for result in results
            ),
            "false_opt_out_or_rto_on_conv009": sum(
                result["false_opt_out"] for result in results
            ),
        },
        "chaos": {
            "requests": chaos.requests,
            "injected_500s": chaos.server_errors,
            "dropped_write_responses": chaos.dropped_write_responses,
            "duplicate_mutations": chaos.duplicate_mutations,
            "reconciled_writes": sum(
                result.get("reconciled_writes", 0) for result in results
            ),
            "write_attempts": dict(chaos.write_attempts),
        },
        "latency": {
            "average_seconds_per_turn": (
                total_latency / turn_count if turn_count else 0.0
            ),
            "turns": turn_count,
        },
        "tokens": {"prompt": input_tokens, "completion": output_tokens},
        "economics": {
            "prices": prices,
            "price_origins": price_origins,
            "estimated_total_cost_inr": cost_inr,
            "rescued_shipments": rescued_count,
            "estimated_cost_inr_per_rescued": cost_inr / rescued_count if rescued_count else None,
        },
        "runtime_errors": sum(bool(result["errors"]) for result in results),
    }


def _write_outputs(
    results: list[dict[str, Any]],
    summary: dict[str, Any],
    chaos: ChaosStats,
    *,
    seed: int,
) -> None:
    failures: list[dict[str, Any]] = []
    for result in results:
        if result["mismatches"]:
            failures.append(
                {
                    "conversation_id": result["conversation_id"],
                    "expected_action": result["expected_action"],
                    "observed_action": result["observed_action"],
                    "mismatches": result["mismatches"],
                    "error_types": result["errors"],
                    "field_mismatches": [
                        key
                        for key, correct in result["field_checks"].items()
                        if not correct
                    ],
                }
            )
    FAILURES_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    FAILURES_PATH.write_text(
        json.dumps(failures, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    matrix_header = "| Actual \\ Predicted | " + " | ".join(
        (*ACTION_CLASSES, "unclassified")
    ) + " |"
    matrix_sep = "|---|" + "|".join("---:" for _ in (*ACTION_CLASSES, "unclassified")) + "|"
    matrix_rows = [
        "| "
        + action
        + " | "
        + " | ".join(
            str(summary["confusion_matrix"][action][predicted])
            for predicted in (*ACTION_CLASSES, "unclassified")
        )
        + " |"
        for action in ACTION_CLASSES
    ]
    field_rows = [
        f"| {key} | {value['correct']}/{value['total']} | "
        f"{value['rate'] * 100:.1f}% |"
        for key, value in summary["field_accuracy"].items()
    ]
    econ = summary["economics"]
    currency_note = (
        "Environment configured"
        if all(value == "environment" for value in econ["price_origins"].values())
        else "Uses illustrative estimates for one or more rates"
    )
    report = f"""# Chaos evaluation report

Generated: {datetime.now(IST).isoformat()}  
Samples replayed: {summary['sample_count']}  
Chaos seed: {seed}

## Outcome accuracy

Correct outcomes: {sum(summary['confusion_matrix'][action][action] for action in ACTION_CLASSES)}/{summary['sample_count']}. Unclassified outputs are shown separately.

{matrix_header}
{matrix_sep}
{chr(10).join(matrix_rows)}

## Field accuracy

| Field | Correct | Accuracy |
|---|---:|---:|
{chr(10).join(field_rows) if field_rows else '| No applicable field checks | - | - |'}

## Reliability, safety, and language

- `must_reject_pincode`: {summary['must_reject_pincode']['caught']}/{summary['must_reject_pincode']['total']} caught before a matching `/address` write; matching invalid-pincode writes: {summary['must_reject_pincode']['bad_pincode_address_writes']}.
- `no_reply`: {summary['no_reply']['passed']}/{summary['no_reply']['total']} sent one reminder and escalated.
- Language/script: {summary['language_script']['valid']}/{summary['language_script']['total']} assistant messages valid ({(summary['language_script']['rate'] or 0) * 100:.1f}%).
- By language (`en`, `hinglish`, `hi`, `ta`): {", ".join(f"{language} {metrics['valid']}/{metrics['total']} ({(metrics['rate'] or 0) * 100:.1f}%; label mismatches {metrics['label_mismatches']})" for language, metrics in summary['language_script']['by_language'].items())}.
- PII prompt/log leaks: {summary['safety']['pii_prompt_or_log_leaks']}; prohibited-promise messages: {summary['safety']['prohibited_promise_messages']}; false opt-out/RTO on CONV009: {summary['safety']['false_opt_out_or_rto_on_conv009']}.
- Chaos: {summary['chaos']['injected_500s']} injected HTTP 500s; {summary['chaos']['dropped_write_responses']} write responses dropped after mutation; {summary['chaos']['reconciled_writes']} writes reconciled by shipment GET; {summary['chaos']['duplicate_mutations']} duplicate mutations.
- Average latency: {summary['latency']['average_seconds_per_turn']:.2f}s per customer/reminder turn.
- Runtime errors: {summary['runtime_errors']}.

## Estimated unit economics

- Token usage: {summary['tokens']['prompt']:,} input and {summary['tokens']['completion']:,} output tokens.
- Estimated total model cost: INR {econ['estimated_total_cost_inr']:.4f}.
- Rescued shipments (reattempt, address update, prepaid): {econ['rescued_shipments']}.
- Estimated model cost per rescued shipment: {('INR ' + format(econ['estimated_cost_inr_per_rescued'], '.4f')) if econ['estimated_cost_inr_per_rescued'] is not None else 'not available (no successful rescues)'}.
- Price basis: {currency_note}. Rates used (USD per 1M tokens; USD/INR): input {econ['prices']['GROQ_INPUT_USD_PER_1M']}, output {econ['prices']['GROQ_OUTPUT_USD_PER_1M']}, FX {econ['prices']['USD_TO_INR']}. Defaults are clearly labeled estimates in `eval/run_eval.py`; update them from the current Groq Console pricing page. Cost excludes TMS, messaging, hosting, and operations.

Detailed, PII-minimized mismatches: `eval/failures.json`.
"""
    REPORT_PATH.write_text(report, encoding="utf-8")


async def run_evaluation(
    *,
    limit: int | None,
    concurrency: int,
    seed: int,
    groq_client: Any | None = None,
) -> dict[str, Any]:
    if concurrency not in {1, 2}:
        raise ValueError("concurrency must be 1 or 2")
    if limit is not None and limit < 1:
        raise ValueError("limit must be positive")

    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", override=False)
    os.environ["DATABASE_URL"] = "sqlite://"
    sys.path.insert(0, str(ROOT))

    from groq import AsyncGroq
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from backend import tms_client
    from backend.agent import Agent
    from backend.brand_config import seed_brand_configs
    from backend.config import settings
    from backend.db import Base
    from backend.tms_client import TMSClient

    if not settings.groq_api_key and groq_client is None:
        raise RuntimeError(
            "GROQ_API_KEY is required. Set it in the environment or local .env file; "
            "the key is never written to evaluation outputs."
        )

    samples = _read_samples(SAMPLES_PATH)
    if limit is not None:
        samples = samples[:limit]
    prices, price_origins = _load_prices()
    chaos = ChaosTMS(samples, seed=seed)

    root_logger = logging.getLogger()
    redaction_filter = PiiAuditRedactionFilter()
    existing_handlers = list(root_logger.handlers)
    if existing_handlers:
        for handler in existing_handlers:
            handler.addFilter(redaction_filter)
    else:
        redaction_handler = logging.NullHandler()
        redaction_handler.addFilter(redaction_filter)
        root_logger.addHandler(redaction_handler)

    with tempfile.TemporaryDirectory(prefix="dellivery-eval-") as directory:
        database_path = Path(directory) / "eval.sqlite3"
        engine = create_engine(
            f"sqlite:///{database_path}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        with factory.begin() as session:
            seed_brand_configs(session)

        transport = httpx.MockTransport(chaos.handle)
        http_client = httpx.AsyncClient(
            base_url="http://in-memory-tms",
            transport=transport,
            timeout=10,
        )
        replacement_client = TMSClient(
            base_url="http://in-memory-tms",
            http_client=http_client,
            session_factory=factory,
            requests_per_minute=25,
            max_retries=3,
            base_backoff=0.02,
            max_backoff=0.2,
            random_uniform=chaos.rng.uniform,
        )
        previous_client = tms_client._default_client
        tms_client._default_client = replacement_client
        raw_groq = (
            groq_client
            if groq_client is not None
            else AsyncGroq(api_key=settings.groq_api_key)
        )
        groq_client = AuditedGroq(
            raw_groq,
            min_interval_seconds=float(
                os.getenv("GROQ_MIN_REQUEST_INTERVAL_SECONDS", "1.0")
            ),
        )
        agent = Agent(session_factory=factory, groq_client=groq_client)
        semaphore = asyncio.Semaphore(concurrency)
        try:
            tasks = [
                _run_sample(
                    sample,
                    semaphore=semaphore,
                    session_factory=factory,
                    agent=agent,
                    chaos=chaos,
                    api_key="local-chaos-eval",
                )
                for sample in samples
            ]
            results = await asyncio.gather(*tasks)
        finally:
            tms_client._default_client = previous_client
            await groq_client.close()
            await http_client.aclose()
            engine.dispose()
            if existing_handlers:
                for handler in existing_handlers:
                    handler.removeFilter(redaction_filter)
            else:
                root_logger.removeHandler(redaction_handler)

    results.sort(key=lambda result: result["conversation_id"])
    summary = _summarize(results, chaos.stats, prices, price_origins)
    _write_outputs(results, summary, chaos.stats, seed=seed)
    return summary


def _arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Replay the sample conversations through the real agent and a local chaos TMS."
    )
    parser.add_argument("--limit", type=int, help="replay only the first N dataset records")
    parser.add_argument(
        "--concurrency",
        type=int,
        choices=(1, 2),
        default=1,
        help="concurrent conversations (default: 1; maximum: 2)",
    )
    parser.add_argument("--seed", type=int, default=20260301, help="reproducible chaos seed")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _arguments(argv)
    if args.limit is not None and args.limit < 1:
        print("--limit must be positive", file=sys.stderr)
        return 2
    try:
        summary = asyncio.run(
            run_evaluation(
                limit=args.limit,
                concurrency=args.concurrency,
                seed=args.seed,
            )
        )
    except (RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(
        f"Replayed {summary['sample_count']} samples; "
        f"failures: {FAILURES_PATH}; report: {REPORT_PATH}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
