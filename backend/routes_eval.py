from typing import Any

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session, sessionmaker

from backend.agent import Agent
from backend.db import SessionLocal
from backend.models import Conversation
from backend import tms_client


class CreateEvalConversation(BaseModel):
    awb: str
    tms_api_key: str


class EvalMessage(BaseModel):
    text: str


def _mappings(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        found = [value]
        for nested in value.values():
            found.extend(_mappings(nested))
        return found
    if isinstance(value, list):
        found = []
        for nested in value:
            found.extend(_mappings(nested))
        return found
    return []


def _find_shipment_record(value: dict[str, Any], awb: str) -> dict[str, Any] | None:
    for candidate in _mappings(value):
        if candidate.get("awb") == awb and (
            "reason_code" in candidate or "customer" in candidate
        ):
            return candidate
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


def create_eval_router(
    *,
    enabled: bool,
    agent: Agent | None = None,
    session_factory: sessionmaker[Session] = SessionLocal,
) -> APIRouter:
    router = APIRouter()
    current_agent = agent or Agent(session_factory=session_factory)
    conversation_keys: dict[int, str] = {}

    @router.post("/api/conversations/{conversation_id}/remind")
    async def remind(conversation_id: int) -> dict[str, Any]:
        try:
            response_text = await current_agent.send_reminder(conversation_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        messages = [{"text": response_text}] if response_text else []
        return {"messages": messages}

    if enabled:
        @router.post("/api/eval/conversations")
        async def create_conversation(
            request: CreateEvalConversation,
        ) -> dict[str, Any]:
            try:
                ndr_response = await tms_client.get_ndr(
                    request.tms_api_key,
                    request.awb,
                )
                ndr = _find_shipment_record(ndr_response, request.awb)
            except httpx.HTTPStatusError as exc:
                status_code = exc.response.status_code
                if status_code != 404 and status_code < 500:
                    raise HTTPException(
                        status_code=502,
                        detail="Could not fetch NDR from TMS",
                    ) from exc
                ndr = None
            except httpx.TransportError:
                ndr = None

            if ndr is None:
                try:
                    shipment = await tms_client.get_shipment(
                        request.tms_api_key,
                        request.awb,
                    )
                except httpx.HTTPError as exc:
                    raise HTTPException(
                        status_code=502,
                        detail="Could not fetch shipment from TMS",
                    ) from exc
                ndr = _find_shipment_record(shipment, request.awb)
                if ndr is None:
                    ndr = shipment.get("shipment") if isinstance(shipment.get("shipment"), dict) else shipment
            reason_code = ndr.get("reason_code")
            if not isinstance(reason_code, str):
                raise HTTPException(
                    status_code=502,
                    detail="TMS NDR did not include reason_code",
                )
            customer = ndr.get("customer")
            preferred_language = (
                customer.get("preferred_language")
                if isinstance(customer, dict)
                else None
            )
            with session_factory.begin() as session:
                conversation = Conversation(
                    awb=request.awb,
                    ndr_id=ndr.get("ndr_id"),
                    brand=ndr.get("brand", ""),
                    reason_code=reason_code,
                    language=preferred_language or "en",
                    status="INITIATED",
                    context=_conversation_context(ndr),
                )
                session.add(conversation)
                session.flush()
                conversation_id = conversation.id
            conversation_keys[conversation_id] = request.tms_api_key
            try:
                opener = await current_agent.start_conversation(
                    conversation_id,
                    request.tms_api_key,
                )
            except LookupError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            return {
                "conversation_id": str(conversation_id),
                "messages": [{"text": opener}],
            }

        @router.post("/api/eval/conversations/{conversation_id}/messages")
        async def create_message(
            conversation_id: int,
            request: EvalMessage,
        ) -> dict[str, Any]:
            api_key = conversation_keys.get(conversation_id)
            if api_key is None:
                raise HTTPException(
                    status_code=404,
                    detail="Conversation not found in this eval session",
                )
            try:
                reply = await current_agent.process_turn(
                    conversation_id,
                    api_key,
                    request.text,
                )
            except LookupError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            messages = [{"text": reply}] if reply else []
            return {"messages": messages}

    return router
