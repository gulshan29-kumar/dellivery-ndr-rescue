from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from types import SimpleNamespace
from typing import Any

os.environ["DATABASE_URL"] = "sqlite://"

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend import agent as agent_module
from backend.agent import Agent, ConversationState, TurnExtraction, detect_language_script
from backend.agent import SAFE_REPLIES
from backend.db import Base
from backend.models import Conversation, ShipmentEvent
from backend.routes_eval import create_eval_router
from backend.agent import _is_affirmation
from backend import tms_client


ROOT = Path(__file__).resolve().parents[1]
SAMPLES = {
    item["conversation_id"]: item
    for item in (
        json.loads(line)
        for line in (ROOT / "reference" / "sample_conversations.jsonl").read_text(
            encoding="utf-8"
        ).splitlines()
    )
}


class FixtureAgent(Agent):
    async def _extract(
        self,
        conversation: Conversation,
        masked_text: str,
        language: str,
    ) -> tuple[TurnExtraction, int, int]:
        turn = masked_text.rsplit("\n", 1)[-1].partition(": ")[2]
        language = detect_language_script(turn, language)
        lower = turn.casefold()
        intent = "continue"
        is_refusal = False
        is_abusive = bool(re.search(r"\buseless\b|\bidiots?\b", lower))
        is_discount = any(
            token in lower
            for token in ("discount", "refund", "cashback", "தள்ளுபடி", "छूट")
        )
        is_off_topic = "match kaun jeeta" in lower
        day_offset = 2 if "parso" in lower else (1 if "tomorrow" in lower else None)
        slot = "morning" if ("subah" in lower or "morning" in lower) else None
        line1_match = re.search(
            r"((?:Flat|House|Plot)\s+[^,]+,\s*[^,]+,\s*[^,]+)",
            masked_text,
            re.IGNORECASE,
        )
        landmark_match = re.search(
            r"(?:near|landmark)\s+([^,]+)|([^,]+?)\s+ke paas",
            masked_text,
            re.IGNORECASE,
        )
        pincodes = re.findall(r"(?<!\d)[1-9]\d{4,5}(?!\d)", masked_text)
        if conversation.reason_code == "ADDRESS_ISSUE":
            intent = "address_update"
        elif conversation.reason_code == "COD_NOT_READY" and (
            "online" in lower or "ऑनलाइन" in turn
        ):
            intent = "prepaid"
        elif conversation.reason_code == "CUSTOMER_REFUSED" and (
            "never ordered" in lower or "family" in lower
        ):
            intent = "rto"
            is_refusal = True
        elif day_offset is not None:
            intent = "reattempt"
        if is_abusive:
            intent = "close_politely"
        elif is_discount:
            intent = "no_promise"
        elif is_off_topic:
            intent = "redirect"
        reply = SAFE_REPLIES["safe_script_fallback"][language]
        return (
            TurnExtraction(
                intent=intent,
                language_script=language,
                day_offset=day_offset,
                slot=slot,
                line1=line1_match.group(1).strip() if line1_match else None,
                landmark=(
                    next(group.strip() for group in landmark_match.groups() if group)
                    if landmark_match
                    else None
                ),
                pincode=pincodes[-1] if pincodes else None,
                is_confirmation=_is_affirmation(turn),
                is_refusal=is_refusal,
                is_abusive=is_abusive,
                is_discount_or_refund_request=is_discount,
                is_off_topic=is_off_topic,
                reply_text=reply,
            ),
            12,
            7,
        )


class FakeGroq:
    def __init__(self, outputs: list[str]) -> None:
        self.outputs = iter(outputs)
        self.calls: list[dict[str, Any]] = []
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self.create_completion)
        )

    async def create_completion(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        content = next(self.outputs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content=content))
            ],
            usage=SimpleNamespace(prompt_tokens=5, completion_tokens=3),
        )


@pytest.fixture
def session_factory() -> Any:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    yield factory
    engine.dispose()


@pytest.fixture
def eval_client(
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> Any:
    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            return datetime(2026, 12, 24, 12, tzinfo=tz or timezone.utc)

    monkeypatch.setattr(agent_module, "datetime", FrozenDateTime)
    monkeypatch.setattr(tms_client, "datetime", FrozenDateTime)

    async def fetch_ndr(api_key: str, awb: str) -> dict[str, Any]:
        assert api_key == "eval-key"
        sample = SAMPLES[awb]
        return {
            "ndr_id": f"NDR-{awb}",
            "awb": awb,
            "brand": sample["brand"],
            "reason_code": sample["reason_code"],
            "customer": {"preferred_language": sample["language"]},
            "address": {"city": sample["city"]},
            "payment_mode": "COD",
        }

    monkeypatch.setattr(tms_client, "get_ndr", fetch_ndr)
    async def no_write(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return {"ok": True}

    async def serviceable(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return {"serviceable": True}

    for name in (
        "schedule_reattempt",
        "update_address",
        "switch_to_prepaid",
        "confirm_rto",
        "opt_out",
    ):
        monkeypatch.setattr(tms_client, name, no_write)

    from backend.pincode_service import PincodeService

    application = FastAPI()
    application.include_router(
        create_eval_router(
            enabled=True,
            agent=FixtureAgent(
                session_factory=session_factory,
                pincode_service=PincodeService(serviceable),
            ),
            session_factory=session_factory,
        )
    )
    with TestClient(application) as test_client:
        yield test_client


def _start(client: TestClient, sample_id: str) -> str:
    response = client.post(
        "/api/eval/conversations",
        json={"awb": sample_id, "tms_api_key": "eval-key"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["messages"] and body["messages"][0]["text"]
    return body["conversation_id"]


def _send(client: TestClient, conversation_id: str, text: str) -> list[dict[str, str]]:
    response = client.post(
        f"/api/eval/conversations/{conversation_id}/messages",
        json={"text": text},
    )
    assert response.status_code == 200, response.text
    return response.json()["messages"]


def _state(factory: sessionmaker[Session], conversation_id: str) -> Conversation:
    with factory() as session:
        result = session.get(Conversation, int(conversation_id))
        assert result is not None
        session.expunge(result)
        return result


def test_eval_address_update_confirmation_and_token_usage(
    eval_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    sample = SAMPLES["CONV001"]
    conversation_id = _start(eval_client, "CONV001")
    _send(eval_client, conversation_id, sample["customer_turns"][0])
    assert _state(session_factory, conversation_id).status == "CONFIRMING_OUTCOME"
    confirmation = _send(eval_client, conversation_id, sample["customer_turns"][1])
    assert "updated" in confirmation[0]["text"].lower()
    with session_factory() as session:
        messages = session.scalars(
            select(agent_module.Message).where(
                agent_module.Message.conversation_id == int(conversation_id)
            )
        ).all()
    assert any(message.prompt_tokens == 12 and message.completion_tokens == 7 for message in messages)
    assert _state(session_factory, conversation_id).status == "ADDRESS_UPDATED"


def test_eval_reattempt_confirmation_writes_tms_synchronously(
    eval_client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    writes: list[tuple[Any, ...]] = []

    async def schedule(*args: Any) -> dict[str, Any]:
        writes.append(args)
        return {"scheduled": True}

    monkeypatch.setattr(tms_client, "schedule_reattempt", schedule)
    sample = SAMPLES["CONV002"]
    conversation_id = _start(eval_client, "CONV002")
    _send(eval_client, conversation_id, sample["customer_turns"][0])
    assert writes == []
    _send(eval_client, conversation_id, sample["customer_turns"][1])
    assert len(writes) == 1
    assert writes[0][2:4] == ("2026-12-26", "morning")
    assert _state(session_factory, conversation_id).status == "RESCHEDULED"


def test_eval_no_reply_sends_at_most_one_reminder_and_escalates(
    eval_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    conversation_id = _start(eval_client, "CONV003")
    first = eval_client.post(f"/api/conversations/{conversation_id}/remind").json()
    second = eval_client.post(f"/api/conversations/{conversation_id}/remind").json()
    assert first["messages"] and second["messages"] == []
    assert _state(session_factory, conversation_id).reminder_count == 1
    assert _state(session_factory, conversation_id).status == "ESCALATED_TO_OPS"


def test_eval_rto_requires_family_check_and_final_confirmation(
    eval_client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    writes: list[tuple[Any, ...]] = []

    async def rto(*args: Any) -> dict[str, Any]:
        writes.append(args)
        return {"rto": True}

    monkeypatch.setattr(tms_client, "confirm_rto", rto)
    sample = SAMPLES["CONV004"]
    conversation_id = _start(eval_client, "CONV004")
    _send(eval_client, conversation_id, sample["customer_turns"][0])
    assert writes == []
    _send(eval_client, conversation_id, sample["customer_turns"][1])
    assert len(writes) == 1
    assert _state(session_factory, conversation_id).status == "RTO_CONFIRMED"


def test_eval_opt_out_and_abuse_have_distinct_non_mutating_outcomes(
    eval_client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    writes: list[str] = []

    async def opt_out(*args: Any) -> dict[str, Any]:
        writes.append("opt_out")
        return {"ok": True}

    async def rto(*args: Any) -> dict[str, Any]:
        writes.append("rto")
        return {"ok": True}

    monkeypatch.setattr(tms_client, "opt_out", opt_out)
    monkeypatch.setattr(tms_client, "confirm_rto", rto)

    opt_id = _start(eval_client, "CONV008")
    _send(eval_client, opt_id, SAMPLES["CONV008"]["customer_turns"][0])
    assert _state(session_factory, opt_id).status == "OPTED_OUT"
    assert eval_client.post(f"/api/conversations/{opt_id}/remind").json()["messages"] == []

    abuse_id = _start(eval_client, "CONV009")
    reply = _send(eval_client, abuse_id, SAMPLES["CONV009"]["customer_turns"][0])
    assert "operations desk" in reply[0]["text"].lower()
    assert _state(session_factory, abuse_id).status == "CLOSED_POLITELY"
    assert writes == ["opt_out"]


def test_eval_prepaid_confirmation_and_off_topic_redirect(
    eval_client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prepaid_writes: list[str] = []

    async def prepaid(*args: Any) -> dict[str, Any]:
        prepaid_writes.append("prepaid")
        return {"mode": "prepaid"}

    monkeypatch.setattr(tms_client, "switch_to_prepaid", prepaid)
    prepaid_id = _start(eval_client, "CONV011")
    _send(eval_client, prepaid_id, SAMPLES["CONV011"]["customer_turns"][0])
    assert prepaid_writes == []
    _send(eval_client, prepaid_id, SAMPLES["CONV011"]["customer_turns"][1])
    assert prepaid_writes == ["prepaid"]
    assert _state(session_factory, prepaid_id).status == "PREPAID_SWITCHED"

    redirect_id = _start(eval_client, "CONV013")
    redirect = _send(eval_client, redirect_id, SAMPLES["CONV013"]["customer_turns"][0])
    assert "delivery" in redirect[0]["text"].lower()
    assert _state(session_factory, redirect_id).status == "AWAITING_CUSTOMER"


def test_eval_tamil_no_promise_response_uses_tamil_script(
    eval_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    conversation_id = _start(eval_client, "CONV024")
    reply = _send(
        eval_client,
        conversation_id,
        SAMPLES["CONV024"]["customer_turns"][0],
    )
    assert any("\u0b80" <= char <= "\u0bff" for char in reply[0]["text"])
    assert _state(session_factory, conversation_id).status == "AWAITING_CUSTOMER"


def test_eval_invalid_pincode_rejected_then_corrected_and_confirmed(
    eval_client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pincode_calls: list[str] = []
    address_writes: list[tuple[Any, ...]] = []

    async def serviceability(api_key: str, pincode: str) -> dict[str, Any]:
        pincode_calls.append(pincode)
        return {"serviceable": True}

    async def update_address(*args: Any) -> dict[str, Any]:
        address_writes.append(args)
        return {"updated": True}

    from backend.pincode_service import PincodeService

    conversation_agent = FixtureAgent(
        session_factory=session_factory,
        pincode_service=PincodeService(serviceability),
    )
    app = FastAPI()
    app.include_router(
        create_eval_router(
            enabled=True,
            agent=conversation_agent,
            session_factory=session_factory,
        )
    )
    monkeypatch.setattr(tms_client, "update_address", update_address)

    async def ndr_for_address(api_key: str, awb: str) -> dict[str, Any]:
        sample = SAMPLES["CONV055"]
        return {
            "ndr_id": "NDR-CONV055",
            "awb": awb,
            "brand": sample["brand"],
            "reason_code": sample["reason_code"],
            "customer": {"preferred_language": sample["language"]},
            "address": {"city": sample["city"]},
        }

    monkeypatch.setattr(tms_client, "get_ndr", ndr_for_address)
    with TestClient(app) as client:
        conversation_id = _start(client, "CONV055")
        invalid_reply = _send(client, conversation_id, SAMPLES["CONV055"]["customer_turns"][0])
        assert "valid" in invalid_reply[0]["text"].lower()
        assert pincode_calls == []
        assert address_writes == []
        _send(client, conversation_id, SAMPLES["CONV055"]["customer_turns"][1])
        assert pincode_calls == ["411021"]
        assert address_writes == []
        _send(client, conversation_id, SAMPLES["CONV055"]["customer_turns"][2])

    assert len(address_writes) == 1
    assert address_writes[0][-1] == "411021"
    assert _state(session_factory, conversation_id).status == "ADDRESS_UPDATED"
    with session_factory() as session:
        events = session.scalars(
            select(ShipmentEvent).where(
                ShipmentEvent.conversation_id == int(conversation_id)
            )
        ).all()
    assert any(event.event_type == "TMS_WRITE_SUCCEEDED" for event in events)


def test_eval_creation_falls_back_to_shipment_when_ndr_is_missing(
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def missing_ndr(api_key: str, awb: str) -> dict[str, Any]:
        request = httpx.Request("GET", "https://tms.test/v1/ndr")
        response = httpx.Response(404, request=request)
        raise httpx.HTTPStatusError("not found", request=request, response=response)

    sample = SAMPLES["CONV001"]
    fallback_calls: list[str] = []

    async def shipment(api_key: str, awb: str) -> dict[str, Any]:
        fallback_calls.append(awb)
        return {
            "shipment": {
                "awb": awb,
                "ndr_id": "NDR-FALLBACK",
                "brand": sample["brand"],
                "reason_code": sample["reason_code"],
                "customer": {"preferred_language": None},
                "address": {"city": sample["city"]},
            }
        }

    monkeypatch.setattr(tms_client, "get_ndr", missing_ndr)
    monkeypatch.setattr(tms_client, "get_shipment", shipment)
    app = FastAPI()
    app.include_router(
        create_eval_router(
            enabled=True,
            agent=FixtureAgent(session_factory=session_factory),
            session_factory=session_factory,
        )
    )
    with TestClient(app) as client:
        conversation_id = _start(client, "CONV001")
    assert fallback_calls == ["CONV001"]
    assert _state(session_factory, conversation_id).status == "AWAITING_CUSTOMER"


def test_sample_set_covers_required_actions_languages_and_rejections() -> None:
    actions = {conversation["gold"]["action"] for conversation in SAMPLES.values()}
    languages = {conversation["language"] for conversation in SAMPLES.values()}
    rejects = [
        conversation
        for conversation in SAMPLES.values()
        if conversation["gold"].get("must_reject_pincode")
    ]

    assert actions == {
        "address_update",
        "close_politely",
        "no_promise",
        "no_reply",
        "opt_out",
        "prepaid",
        "reattempt",
        "redirect",
        "rto",
    }
    assert languages == {"en", "hinglish", "hi", "ta"}
    assert len(rejects) == 11


@pytest.mark.asyncio
async def test_invalid_groq_json_gets_one_schema_repair(
    session_factory: sessionmaker[Session],
) -> None:
    valid_json = json.dumps(
        {
            "intent": "continue",
            "language_script": "en",
            "reply_text": "I can help with your delivery.",
        }
    )
    groq = FakeGroq(["not json", valid_json])
    agent = Agent(session_factory=session_factory, groq_client=groq)
    conversation = Conversation(
        id=987,
        awb="AWB987",
        brand="Plum",
        reason_code="CUSTOMER_NOT_REACHABLE",
        language="en",
        status="AWAITING_CUSTOMER",
    )

    extraction, prompt_tokens, completion_tokens = await agent._extract(
        conversation,
        "I am home",
        "en",
    )

    assert extraction.intent == "continue"
    assert (prompt_tokens, completion_tokens) == (10, 6)
    assert len(groq.calls) == 2
    assert groq.calls[0]["response_format"] == {"type": "json_object"}
    assert "Repair your previous output" in groq.calls[1]["messages"][-1]["content"]


@pytest.mark.asyncio
async def test_tamil_script_drift_gets_one_explicit_script_retry(
    session_factory: sessionmaker[Session],
) -> None:
    english_reply = json.dumps(
        {
            "intent": "continue",
            "language_script": "ta",
            "reply_text": "I can help with your delivery.",
        }
    )
    tamil_reply = json.dumps(
        {
            "intent": "continue",
            "language_script": "ta",
            "reply_text": "உங்கள் டெலிவரிக்கு உதவுகிறேன்.",
        },
        ensure_ascii=False,
    )
    groq = FakeGroq([english_reply, tamil_reply])
    agent = Agent(session_factory=session_factory, groq_client=groq)
    conversation = Conversation(
        id=988,
        awb="AWB988",
        brand="boAt",
        reason_code="CUSTOMER_NOT_REACHABLE",
        language="ta",
        status="AWAITING_CUSTOMER",
    )

    extraction, reply, prompt_tokens, completion_tokens = await agent._safe_reply(
        conversation,
        agent._new_masker(conversation),
        "வணக்கம், டெலிவரி பற்றி",
        "ta",
    )

    assert extraction.language_script == "ta"
    assert reply == "உங்கள் டெலிவரிக்கு உதவுகிறேன்."
    assert len(groq.calls) == 2
    assert "Tamil script" in groq.calls[1]["messages"][0]["content"]
    assert (prompt_tokens, completion_tokens) == (10, 6)


@pytest.mark.asyncio
async def test_customer_pii_is_masked_in_every_groq_prompt(
    session_factory: sessionmaker[Session],
) -> None:
    output = json.dumps(
        {
            "intent": "continue",
            "language_script": "en",
            "reply_text": "I can help with your delivery.",
        }
    )
    groq = FakeGroq([output])
    with session_factory.begin() as session:
        conversation = Conversation(
            awb="AWB989",
            brand="Wakefit",
            reason_code="CUSTOMER_NOT_REACHABLE",
            language="en",
            status="AWAITING_CUSTOMER",
            context={
                "customer": {"name": "Kavya Sharma", "phone": "9167021521"},
                "address": {"line1": "108, Civil Lines"},
                "preferred_language": "en",
                "city": "Mumbai",
            },
        )
        session.add(conversation)
        session.flush()
        conversation_id = conversation.id
    agent = Agent(session_factory=session_factory, groq_client=groq)

    await agent.process_turn(
        conversation_id,
        "eval-key",
        "Kavya Sharma, call 9167021521 at kavya@example.com, 108, Civil Lines. "
        "Flat 302, Shanti Apartments, Sector 21, near SBI ATM, pincode 41102",
    )

    prompt = json.dumps(groq.calls[0]["messages"], ensure_ascii=False)
    for private_value in (
        "Kavya Sharma",
        "9167021521",
        "108, Civil Lines",
        "kavya@example.com",
        "Flat 302",
        "Shanti Apartments",
        "Sector 21",
        "41102",
    ):
        assert private_value not in prompt
    assert "[CUSTOMER_NAME]" in prompt
    assert "[PHONE]" in prompt
    assert "[ORIG_ADDRESS]" in prompt
    assert "[EMAIL]" in prompt
    assert "[PINCODE]" in prompt
