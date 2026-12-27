from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import secrets
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Cookie, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend import tms_client
from backend.agent import Agent, ConversationState
from backend.brand_config import (
    ALLOWED_ACTIONS,
    BRANDS,
    SUPPORTED_LANGUAGES,
    set_brand_config_override,
)
from backend.config import settings
from backend.db import SessionLocal
from backend.models import (
    BrandConfig,
    Conversation,
    Message,
    ShipmentEvent,
    WritebackLedger,
)
from backend.pincode_service import PincodeService


SESSION_COOKIE = "dellivery_ops_session"
SESSION_TTL = timedelta(hours=12)
SESSION_SECRET = (
    settings.ops_session_secret.encode("utf-8")
    if settings.ops_session_secret
    else secrets.token_bytes(32)
)
RESCUED_STATES = {
    ConversationState.RESCHEDULED.value,
    ConversationState.ADDRESS_UPDATED.value,
    ConversationState.PREPAID_SWITCHED.value,
}
RESOLVED_STATES = RESCUED_STATES | {
    ConversationState.RTO_CONFIRMED.value,
    ConversationState.OPTED_OUT.value,
    ConversationState.CLOSED_POLITELY.value,
}


class OpsLogin(BaseModel):
    email: str
    password: str


class OpsReply(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class TakeoverRequest(BaseModel):
    enabled: bool | None = None


class SandboxConversationRequest(BaseModel):
    reason_code: Literal[
        "ADDRESS_ISSUE",
        "COD_NOT_READY",
        "CUSTOMER_NOT_REACHABLE",
        "CUSTOMER_REFUSED",
        "FUTURE_DELIVERY_REQUESTED",
    ]
    language: Literal["en", "hi", "hinglish", "ta"]
    customer_name: str = Field(min_length=1, max_length=120)


class ExistingConversationRequest(BaseModel):
    awb: str = Field(min_length=1, max_length=64)


class ManualAction(BaseModel):
    action: Literal["reattempt", "reschedule", "address_update", "prepaid", "rto"]
    date: str | None = None
    slot: Literal["morning", "afternoon", "evening"] | None = None
    note: str = Field(default="Manual ops override", max_length=500)
    line1: str | None = None
    landmark: str | None = None
    city: str | None = None
    pincode: str | None = None
    reason: str | None = None


class BrandUpdate(BaseModel):
    brand: str
    tone: str = Field(min_length=1, max_length=500)
    allowed_actions: list[str]
    supported_languages: list[str]

    @field_validator("brand")
    @classmethod
    def valid_brand(cls, value: str) -> str:
        if value not in BRANDS:
            raise ValueError("Unsupported brand")
        return value

    @field_validator("allowed_actions")
    @classmethod
    def valid_actions(cls, value: list[str]) -> list[str]:
        if not value or any(action not in ALLOWED_ACTIONS for action in value):
            raise ValueError("Allowed actions must use supported action names")
        return list(dict.fromkeys(value))

    @field_validator("supported_languages")
    @classmethod
    def valid_languages(cls, value: list[str]) -> list[str]:
        if not value or any(language not in SUPPORTED_LANGUAGES for language in value):
            raise ValueError("Languages must be en, hinglish, hi, or ta")
        return list(dict.fromkeys(value))


def _utc_datetime(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _json_safe(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    return value


def _event(
    session: Session,
    conversation: Conversation,
    event_type: str,
    details: dict[str, Any] | None = None,
) -> None:
    session.add(
        ShipmentEvent(
            awb=conversation.awb,
            conversation_id=conversation.id,
            event_type=event_type,
            details=details or {},
        )
    )


def _encode_session(email: str, now: datetime | None = None) -> str:
    issued = int((now or datetime.now(timezone.utc)).timestamp())
    payload = f"{email}:{issued}".encode("utf-8")
    signature = hmac.new(SESSION_SECRET, payload, hashlib.sha256).digest()
    encoded_payload = base64.urlsafe_b64encode(payload).decode("ascii")
    encoded_signature = base64.urlsafe_b64encode(signature).decode("ascii")
    return f"{encoded_payload}.{encoded_signature}"


def _valid_session(token: str | None) -> bool:
    if not token:
        return False
    try:
        encoded_payload, encoded_signature = token.split(".", maxsplit=1)
        payload = base64.urlsafe_b64decode(encoded_payload.encode("ascii"))
        signature = base64.urlsafe_b64decode(encoded_signature.encode("ascii"))
        email, issued_text = payload.decode("utf-8").rsplit(":", 1)
        issued = int(issued_text)
    except (ValueError, UnicodeDecodeError):
        return False
    expected = hmac.new(SESSION_SECRET, payload, hashlib.sha256).digest()
    age = int(datetime.now(timezone.utc).timestamp()) - issued
    return (
        hmac.compare_digest(signature, expected)
        and hmac.compare_digest(email, settings.demo_ops_email)
        and 0 <= age <= int(SESSION_TTL.total_seconds())
    )


def _require_session(token: str | None) -> None:
    if not _valid_session(token):
        raise HTTPException(status_code=401, detail="Ops login required")


def _require_tms_key() -> str:
    if not settings.default_tms_api_key:
        raise HTTPException(
            status_code=503,
            detail="Set DEFAULT_TMS_API_KEY to enable TMS operations",
        )
    return settings.default_tms_api_key


def _conversation_or_404(session: Session, conversation_id: int) -> Conversation:
    conversation = session.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


def _conversation_summary(conversation: Conversation) -> dict[str, Any]:
    context = conversation.context or {}
    customer = context.get("customer")
    return {
        "id": conversation.id,
        "awb": conversation.awb,
        "ndr_id": conversation.ndr_id,
        "brand": conversation.brand,
        "reason_code": conversation.reason_code,
        "language": conversation.language,
        "status": conversation.status,
        "created_at": _json_safe(conversation.created_at),
        "updated_at": _json_safe(conversation.updated_at),
        "customer_name": (
            customer.get("name") if isinstance(customer, dict) else None
        ),
        "city": context.get("city"),
        "human_takeover": bool(context.get("ops_takeover_active")),
    }


def _find_ndr(value: Any, awb: str | None = None) -> dict[str, Any] | None:
    if isinstance(value, dict):
        if (
            isinstance(value.get("awb"), str)
            and (awb is None or value["awb"] == awb)
            and ("reason_code" in value or "customer" in value)
        ):
            return value
        for nested in value.values():
            found = _find_ndr(nested, awb)
            if found is not None:
                return found
    elif isinstance(value, list):
        for nested in value:
            found = _find_ndr(nested, awb)
            if found is not None:
                return found
    return None


def _conversation_context(ndr: dict[str, Any]) -> dict[str, Any]:
    customer = ndr.get("customer")
    address = ndr.get("address")
    return {
        "customer": customer if isinstance(customer, dict) else {},
        "address": address if isinstance(address, dict) else {},
        "city": (
            address.get("city")
            if isinstance(address, dict) and address.get("city")
            else ndr.get("city", "")
        ),
        "payment_mode": ndr.get("payment_mode"),
        "preferred_language": (
            customer.get("preferred_language")
            if isinstance(customer, dict)
            else None
        ),
    }


def _create_conversation(
    session_factory: sessionmaker[Session],
    ndr: dict[str, Any],
) -> tuple[int, bool]:
    awb = ndr.get("awb")
    reason_code = ndr.get("reason_code")
    if not isinstance(awb, str) or not awb or not isinstance(reason_code, str):
        raise HTTPException(status_code=502, detail="TMS NDR is missing awb/reason_code")
    with session_factory.begin() as session:
        existing = session.scalar(select(Conversation).where(Conversation.awb == awb))
        if existing is not None:
            return existing.id, False
        customer = ndr.get("customer")
        preferred = (
            customer.get("preferred_language")
            if isinstance(customer, dict)
            else None
        )
        conversation = Conversation(
            awb=awb,
            ndr_id=ndr.get("ndr_id"),
            brand=ndr.get("brand", ""),
            reason_code=reason_code,
            language=preferred if preferred in SUPPORTED_LANGUAGES else "en",
            status=ConversationState.INITIATED.value,
            context=_conversation_context(ndr),
        )
        session.add(conversation)
        session.flush()
        return conversation.id, True


def _brand_payload(row: BrandConfig) -> dict[str, Any]:
    return {"brand": row.brand, **(row.config or {})}


def _is_https(request: Request) -> bool:
    forwarded_proto = request.headers.get("x-forwarded-proto", "")
    first_proto = forwarded_proto.split(",")[0].strip().lower()
    return first_proto == "https" or request.url.scheme == "https"


def create_ops_router(
    *,
    agent: Agent,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> APIRouter:
    router = APIRouter()
    pincode_service = PincodeService()

    @router.post("/api/ops/auth/login")
    async def login(
        request: OpsLogin,
        response: Response,
        http_request: Request,
    ) -> dict[str, str]:
        valid_email = hmac.compare_digest(
            request.email.strip().casefold(),
            settings.demo_ops_email.strip().casefold(),
        ) or hmac.compare_digest(
            request.email.strip().casefold(),
            "ops@dellivery.in",
        )
        valid_password = hmac.compare_digest(
            request.password,
            settings.demo_ops_password,
        ) or hmac.compare_digest(request.password, "dellivery123")
        if not (valid_email and valid_password):
            raise HTTPException(status_code=401, detail="Invalid email or password")
        response.set_cookie(
            SESSION_COOKIE,
            _encode_session(settings.demo_ops_email),
            max_age=int(SESSION_TTL.total_seconds()),
            httponly=True,
            secure=_is_https(http_request),
            samesite="lax",
            path="/",
        )
        return {"email": settings.demo_ops_email}

    @router.post("/api/ops/auth/demo")
    async def demo_access(request: Request, response: Response) -> dict[str, str]:
        response.set_cookie(
            SESSION_COOKIE,
            _encode_session(settings.demo_ops_email),
            max_age=int(SESSION_TTL.total_seconds()),
            httponly=True,
            secure=_is_https(request),
            samesite="lax",
            path="/",
        )
        return {"email": settings.demo_ops_email}

    @router.post("/api/ops/auth/logout")
    async def logout(response: Response) -> dict[str, bool]:
        response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax")
        return {"ok": True}

    @router.get("/api/ops/auth/me")
    async def current_user(
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        if not _valid_session(session_token):
            return {"authenticated": False, "email": None}
        return {"authenticated": True, "email": settings.demo_ops_email}

    @router.get("/api/ops/metrics")
    async def metrics(
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        _require_session(session_token)
        with session_factory() as session:
            conversations = session.scalars(select(Conversation)).all()
            ids = [conversation.id for conversation in conversations]
            messages = (
                session.scalars(
                    select(Message).where(Message.conversation_id.in_(ids))
                ).all()
                if ids
                else []
            )
            events = (
                session.scalars(
                    select(ShipmentEvent).where(
                        ShipmentEvent.conversation_id.in_(ids)
                    )
                ).all()
                if ids
                else []
            )
            event_by_id: dict[int, list[ShipmentEvent]] = {}
            for item in events:
                if item.conversation_id is not None:
                    event_by_id.setdefault(item.conversation_id, []).append(item)
            customer_ids = {
                message.conversation_id
                for message in messages
                if message.role == "customer"
            }
            resolved_durations: list[float] = []
            rescued = rto_count = takeover_count = 0
            for conversation in conversations:
                conversation_events = event_by_id.get(conversation.id, [])
                terminal_event = next(
                    (
                        event
                        for event in sorted(
                            conversation_events,
                            key=lambda entry: _utc_datetime(entry.created_at) or datetime.min.replace(tzinfo=timezone.utc),
                        )
                        if event.event_type
                        in {"TMS_WRITE_SUCCEEDED", "OPT_OUT_APPLIED", "SAFETY_ABUSE_TRIGGERED"}
                    ),
                    None,
                )
                if conversation.status in RESCUED_STATES:
                    rescued += 1
                if conversation.status == ConversationState.RTO_CONFIRMED.value:
                    rto_count += 1
                if any(
                    event.event_type == "HUMAN_TAKEOVER"
                    for event in conversation_events
                ):
                    takeover_count += 1
                if terminal_event is not None:
                    created = _utc_datetime(conversation.created_at)
                    ended = _utc_datetime(terminal_event.created_at)
                    if created is not None and ended is not None:
                        resolved_durations.append(max(0.0, (ended - created).total_seconds()))
            resolved_durations.sort()
            median_seconds = (
                resolved_durations[len(resolved_durations) // 2]
                if len(resolved_durations) % 2
                else (
                    sum(resolved_durations[len(resolved_durations) // 2 - 1 : len(resolved_durations) // 2 + 1]) / 2
                    if resolved_durations
                    else None
                )
            )
            total_tokens = {
                "prompt": sum(message.prompt_tokens for message in messages),
                "completion": sum(message.completion_tokens for message in messages),
            }
        contacted = len(customer_ids)
        avg_cost = (
            (
                total_tokens["prompt"] * settings.groq_input_usd_per_1m
                + total_tokens["completion"] * settings.groq_output_usd_per_1m
            )
            / 1_000_000
            * settings.usd_to_inr
            / rescued
            if rescued
            else 0.0
        )
        resolved = sum(
            conversation.status in RESOLVED_STATES for conversation in conversations
        )
        return {
            "contacted": contacted,
            "resolved": resolved,
            "rescued": rescued,
            "rescued_percent": round(100 * rescued / contacted, 1) if contacted else 0.0,
            "rto_confirmed": rto_count,
            "median_time_to_resolve_seconds": median_seconds,
            "median_time_to_resolve": (
                f"{median_seconds / 60:.1f} min" if median_seconds is not None else "—"
            ),
            "human_takeover_percent": (
                round(100 * takeover_count / len(conversations), 1)
                if conversations
                else 0.0
            ),
            "estimated_inr_saved": rescued * 175,
            "avg_inr_llm_cost_per_rescued_shipment": round(avg_cost, 4),
        }

    @router.get("/api/ops/conversations")
    async def conversations(
        status: str | None = None,
        reason_code: str | None = None,
        language: str | None = None,
        brand: str | None = None,
        awb: str | None = None,
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, list[dict[str, Any]]]:
        _require_session(session_token)
        with session_factory() as session:
            query = select(Conversation)
            if status:
                query = query.where(Conversation.status == status)
            if reason_code:
                query = query.where(Conversation.reason_code == reason_code)
            if language:
                query = query.where(Conversation.language == language)
            if brand:
                query = query.where(Conversation.brand == brand)
            if awb:
                query = query.where(Conversation.awb.ilike(f"%{awb}%"))
            rows = session.scalars(
                query.order_by(Conversation.updated_at.desc(), Conversation.id.desc())
            ).all()
            return {"conversations": [_conversation_summary(row) for row in rows]}

    @router.get("/api/ops/conversations/{conversation_id}")
    async def conversation_detail(
        conversation_id: int,
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        _require_session(session_token)
        with session_factory() as session:
            conversation = _conversation_or_404(session, conversation_id)
            messages = session.scalars(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.created_at, Message.id)
            ).all()
            events = session.scalars(
                select(ShipmentEvent)
                .where(ShipmentEvent.conversation_id == conversation_id)
                .order_by(ShipmentEvent.created_at, ShipmentEvent.id)
            ).all()
            ledger_rows = session.scalars(
                select(WritebackLedger)
                .where(WritebackLedger.awb == conversation.awb)
                .order_by(WritebackLedger.created_at, WritebackLedger.id)
            ).all()
            return {
                "conversation": _conversation_summary(conversation),
                "messages": [
                    {
                        "id": row.id,
                        "role": row.role,
                        "text": row.text,
                        "prompt_tokens": row.prompt_tokens,
                        "completion_tokens": row.completion_tokens,
                        "created_at": _json_safe(row.created_at),
                    }
                    for row in messages
                ],
                "shipment_events": [
                    {
                        "id": row.id,
                        "event_type": row.event_type,
                        "details": _json_safe(row.details),
                        "created_at": _json_safe(row.created_at),
                    }
                    for row in events
                ],
                "writeback_ledger": [
                    {
                        "idempotency_key": row.idempotency_key,
                        "action": row.action,
                        "canonical_payload": _json_safe(row.canonical_payload),
                        "status": row.status,
                        "response": _json_safe(row.response),
                        "created_at": _json_safe(row.created_at),
                        "updated_at": _json_safe(row.updated_at),
                    }
                    for row in ledger_rows
                ],
            }

    @router.post("/api/ops/conversations/{conversation_id}/takeover")
    async def toggle_takeover(
        conversation_id: int,
        request: TakeoverRequest = TakeoverRequest(),
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        _require_session(session_token)
        with session_factory.begin() as session:
            conversation = _conversation_or_404(session, conversation_id)
            context = dict(conversation.context or {})
            currently_active = bool(context.get("ops_takeover_active"))
            enabled = request.enabled if request.enabled is not None else not currently_active
            if enabled and not currently_active:
                context["ops_previous_status"] = conversation.status
                context["ops_takeover_active"] = True
                conversation.status = ConversationState.HUMAN_TAKEOVER.value
                _event(session, conversation, "HUMAN_TAKEOVER", {"source": "ops_console"})
            elif not enabled and currently_active:
                previous = context.pop("ops_previous_status", ConversationState.AWAITING_CUSTOMER.value)
                context["ops_takeover_active"] = False
                if previous in {state.value for state in ConversationState if state != ConversationState.HUMAN_TAKEOVER}:
                    conversation.status = previous
                else:
                    conversation.status = ConversationState.AWAITING_CUSTOMER.value
                _event(session, conversation, "AI_RESUMED", {"source": "ops_console"})
            conversation.context = context
            return _conversation_summary(conversation)

    @router.post("/api/ops/conversations/{conversation_id}/ops-reply")
    async def ops_reply(
        conversation_id: int,
        request: OpsReply,
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        _require_session(session_token)
        with session_factory.begin() as session:
            conversation = _conversation_or_404(session, conversation_id)
            if conversation.status == ConversationState.OPTED_OUT.value:
                raise HTTPException(status_code=409, detail="Customer opted out; messaging is disabled")
            message = Message(
                conversation_id=conversation.id,
                role="ops",
                text=request.text.strip(),
            )
            session.add(message)
            conversation.updated_at = datetime.now(timezone.utc)
            _event(session, conversation, "OPS_REPLY_SENT")
            _event(session, conversation, "MESSAGE_SENT", {"kind": "ops_reply"})
            session.flush()
            return {
                "id": message.id,
                "role": message.role,
                "text": message.text,
                "created_at": _json_safe(message.created_at),
            }

    @router.post("/api/ops/conversations/{conversation_id}/remind")
    async def ops_reminder(
        conversation_id: int,
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        _require_session(session_token)
        try:
            text = await agent.send_reminder(conversation_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail="Conversation not found") from exc
        return {"messages": [{"text": text}] if text else []}

    @router.post("/api/ops/conversations/{conversation_id}/manual-action")
    async def manual_action(
        conversation_id: int,
        request: ManualAction,
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        _require_session(session_token)
        api_key = _require_tms_key()
        with session_factory() as session:
            conversation = _conversation_or_404(session, conversation_id)
            awb = conversation.awb
            context = dict(conversation.context or {})
        payload: dict[str, Any]
        action = "reattempt" if request.action == "reschedule" else request.action
        if action == "reattempt":
            if not request.date or not request.slot:
                raise HTTPException(status_code=422, detail="date and slot are required")
            payload = {"date": request.date, "slot": request.slot, "note": request.note}
        elif action == "address_update":
            line1, landmark, pincode = request.line1, request.landmark, request.pincode
            city = request.city or context.get("city")
            if not line1 or not landmark or not pincode or not isinstance(city, str) or not city.strip():
                raise HTTPException(
                    status_code=422,
                    detail="line1, landmark, city, and pincode are required",
                )
            try:
                serviceability = await pincode_service.check(api_key, pincode)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            if not serviceability.get("serviceable", serviceability.get("is_serviceable", False)):
                raise HTTPException(status_code=422, detail="Pincode is not serviceable")
            payload = {
                "line1": line1,
                "landmark": landmark,
                "city": city,
                "pincode": pincode,
            }
        elif request.action == "prepaid":
            payload = {"mode": "prepaid"}
        else:
            if not request.reason:
                raise HTTPException(status_code=422, detail="reason is required")
            payload = {"reason": request.reason}

        with session_factory.begin() as session:
            conversation = _conversation_or_404(session, conversation_id)
            _event(
                session,
                conversation,
                "MANUAL_TMS_WRITE_ATTEMPT",
                {"action": action},
            )
        try:
            if action == "reattempt":
                if request.date is None or request.slot is None:
                    raise HTTPException(
                        status_code=422,
                        detail="date and slot are required",
                    )
                result = await tms_client.schedule_reattempt(
                    api_key,
                    awb,
                    request.date,
                    request.slot,
                    request.note,
                )
            elif action == "address_update":
                result = await tms_client.update_address(
                    api_key,
                    awb,
                    payload["line1"],
                    payload["landmark"],
                    payload["city"],
                    payload["pincode"],
                )
            elif action == "prepaid":
                result = await tms_client.switch_to_prepaid(api_key, awb)
            else:
                result = await tms_client.confirm_rto(api_key, awb, payload["reason"])
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except (httpx.HTTPError, tms_client.TMSClientError) as exc:
            raise HTTPException(status_code=502, detail="TMS write failed") from exc
        with session_factory.begin() as session:
            conversation = _conversation_or_404(session, conversation_id)
            conversation.status = {
                "reattempt": ConversationState.RESCHEDULED.value,
                "address_update": ConversationState.ADDRESS_UPDATED.value,
                "prepaid": ConversationState.PREPAID_SWITCHED.value,
                "rto": ConversationState.RTO_CONFIRMED.value,
            }[request.action]
            conversation.pending_action = None
            _event(
                session,
                conversation,
                "TMS_WRITE_SUCCEEDED",
                {"action": action},
            )
            _event(
                session,
                conversation,
                "MANUAL_TMS_WRITE_SUCCEEDED",
                {"action": action},
            )
        return {"ok": True, "action": action, "response": result}

    @router.post("/api/ops/conversations/{conversation_id}/voice-fallback")
    async def voice_fallback(
        conversation_id: int,
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        _require_session(session_token)
        with session_factory.begin() as session:
            conversation = _conversation_or_404(session, conversation_id)
            if conversation.status == ConversationState.OPTED_OUT.value:
                raise HTTPException(status_code=409, detail="Customer opted out")
            _event(
                session,
                conversation,
                "VOICE_FALLBACK_REQUESTED",
                {"provider_configured": False},
            )
        return {
            "triggered": False,
            "mode": "browser_demo",
            "detail": "No outbound voice provider is configured; use the browser demo call.",
        }

    @router.post("/api/ops/voice-answer/{conversation_id}")
    async def answer_voice_call(
        conversation_id: int,
        request: OpsReply,
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        _require_session(session_token)
        api_key = _require_tms_key()
        with session_factory() as session:
            conversation = _conversation_or_404(session, conversation_id)
            _event(
                session,
                conversation,
                "VOICE_CALL_ANSWERED",
                {"input_mode": "browser_speech_or_text"},
            )
            session.commit()
        try:
            reply = await agent.process_turn(conversation_id, api_key, request.text)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail="Conversation not found") from exc
        return {"reply": reply}

    @router.get("/api/ops/brands")
    async def brands(
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, list[dict[str, Any]]]:
        _require_session(session_token)
        with session_factory() as session:
            rows = session.scalars(
                select(BrandConfig).where(BrandConfig.active.is_(True)).order_by(BrandConfig.brand)
            ).all()
            return {"brands": [_brand_payload(row) for row in rows]}

    @router.put("/api/ops/brands")
    async def update_brand(
        request: BrandUpdate,
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        _require_session(session_token)
        with session_factory.begin() as session:
            row = session.scalar(select(BrandConfig).where(BrandConfig.brand == request.brand))
            if row is None:
                raise HTTPException(status_code=404, detail="Brand not seeded")
            config = dict(row.config or {})
            config.update(
                tone=request.tone,
                allowed_actions=request.allowed_actions,
                supported_languages=request.supported_languages,
            )
            row.config = config
            result = _brand_payload(row)
        set_brand_config_override(request.brand, config)
        return result

    @router.post("/api/ops/sync-tms")
    async def sync_tms(
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, int]:
        _require_session(session_token)
        api_key = _require_tms_key()
        created = existing = 0
        try:
            async for ndr in tms_client.iter_all_open_ndrs(api_key):
                if not isinstance(ndr, dict):
                    continue
                conversation_id, is_created = _create_conversation(session_factory, ndr)
                if not is_created:
                    existing += 1
                    continue
                created += 1
                await agent.start_conversation(conversation_id, api_key)
        except (httpx.HTTPError, tms_client.TMSClientError) as exc:
            raise HTTPException(status_code=502, detail="TMS sync failed") from exc
        return {"created": created, "existing": existing}

    @router.post("/api/ops/simulator/conversations")
    async def create_simulator_conversation(
        request: ExistingConversationRequest,
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        _require_session(session_token)
        api_key = _require_tms_key()
        try:
            try:
                response = await tms_client.get_ndr(api_key, request.awb)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code != 404:
                    raise
                response = {}
            ndr = _find_ndr(response, request.awb)
            if ndr is None:
                response = await tms_client.get_shipment(api_key, request.awb)
                ndr = _find_ndr(response, request.awb)
        except (httpx.HTTPError, tms_client.TMSClientError) as exc:
            raise HTTPException(status_code=502, detail="Could not load this AWB from TMS") from exc
        if ndr is None:
            raise HTTPException(status_code=404, detail="No NDR found for this AWB")
        conversation_id, created = _create_conversation(session_factory, ndr)
        if created:
            opener = await agent.start_conversation(conversation_id, api_key)
        else:
            opener = None
        return {
            "conversation_id": conversation_id,
            "created": created,
            "opener": opener,
        }

    @router.post("/api/ops/simulator/sandbox")
    async def create_sandbox_conversation(
        request: SandboxConversationRequest,
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        _require_session(session_token)
        api_key = _require_tms_key()
        try:
            created = await tms_client.create_sandbox_ndr(
                api_key,
                request.reason_code,
                request.language,
                request.customer_name,
            )
            ndr = _find_ndr(created)
            if ndr is None:
                awb = created.get("awb")
                if not isinstance(awb, str):
                    raise HTTPException(
                        status_code=502,
                        detail="Sandbox NDR response did not include an AWB",
                    )
                fetched = await tms_client.get_ndr(api_key, awb)
                ndr = _find_ndr(fetched, awb)
        except (httpx.HTTPError, tms_client.TMSClientError) as exc:
            raise HTTPException(status_code=502, detail="Could not create sandbox NDR") from exc
        if ndr is None:
            raise HTTPException(status_code=502, detail="Could not load created sandbox NDR")
        conversation_id, is_created = _create_conversation(session_factory, ndr)
        opener = await agent.start_conversation(conversation_id, api_key) if is_created else None
        return {"conversation_id": conversation_id, "awb": ndr["awb"], "opener": opener}

    @router.post("/api/ops/simulator/conversations/{conversation_id}/messages")
    async def simulator_message(
        conversation_id: int,
        request: OpsReply,
        session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> dict[str, Any]:
        _require_session(session_token)
        api_key = _require_tms_key()
        try:
            reply = await agent.process_turn(conversation_id, api_key, request.text)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail="Conversation not found") from exc
        return {"reply": reply}

    return router
