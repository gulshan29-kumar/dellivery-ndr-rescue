import os

os.environ["DATABASE_URL"] = "sqlite://"

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend import tms_client
from backend.agent import Agent
from backend.brand_config import load_brand_config_overrides, seed_brand_configs
from backend.config import IST, settings
from backend.db import Base
from backend.models import BrandConfig, Conversation, Message, ShipmentEvent
from backend.routes_ops import create_ops_router


@pytest.fixture
def ops_client(monkeypatch: pytest.MonkeyPatch) -> Any:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory.begin() as session:
        seed_brand_configs(session)
    with factory() as session:
        load_brand_config_overrides(session)
    monkeypatch.setattr(settings, "default_tms_api_key", "ops-test-key")
    app = FastAPI()
    app.include_router(
        create_ops_router(
            agent=Agent(session_factory=factory),
            session_factory=factory,
        )
    )
    with TestClient(app) as client:
        client.post("/api/ops/auth/demo")
        yield client, factory
    engine.dispose()


def _insert_conversation(factory: sessionmaker[Session]) -> int:
    with factory.begin() as session:
        conversation = Conversation(
            awb="OPS-AWB-001",
            brand="Bewakoof",
            reason_code="CUSTOMER_NOT_REACHABLE",
            language="en",
            status="AWAITING_CUSTOMER",
            context={"customer": {"name": "Demo Customer"}, "city": "Pune"},
        )
        session.add(conversation)
        session.flush()
        conversation_id = conversation.id
        session.add(
            Message(
                conversation_id=conversation_id,
                role="customer",
                text="I was not home.",
            )
        )
        session.add(
            ShipmentEvent(
                awb=conversation.awb,
                conversation_id=conversation_id,
                event_type="CONVERSATION_STARTED",
                details={},
            )
        )
    return conversation_id


def test_demo_auth_metrics_filters_and_detail(ops_client: Any) -> None:
    client, factory = ops_client
    conversation_id = _insert_conversation(factory)

    assert client.get("/api/ops/auth/me").status_code == 200
    listed = client.get(
        "/api/ops/conversations",
        params={"brand": "Bewakoof", "language": "en", "awb": "AWB-001"},
    )
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["conversations"]] == [conversation_id]
    detail = client.get(f"/api/ops/conversations/{conversation_id}")
    assert detail.status_code == 200
    assert detail.json()["messages"][0]["text"] == "I was not home."
    assert detail.json()["shipment_events"][0]["event_type"] == "CONVERSATION_STARTED"
    metrics = client.get("/api/ops/metrics").json()
    assert metrics["contacted"] == 1
    assert metrics["resolved"] == 0
    assert metrics["estimated_inr_saved"] == 0
    client.post("/api/ops/auth/logout")
    assert client.get("/api/ops/metrics").status_code == 401
    client.post("/api/ops/auth/demo")
    assert client.get("/api/ops/auth/me").json()["authenticated"] is True


def test_takeover_pauses_agent_and_ops_reply_is_audited(ops_client: Any) -> None:
    client, factory = ops_client
    conversation_id = _insert_conversation(factory)

    takeover = client.post(
        f"/api/ops/conversations/{conversation_id}/takeover",
        json={"enabled": True},
    )
    assert takeover.status_code == 200
    assert takeover.json()["human_takeover"] is True
    assert client.post(
        f"/api/ops/simulator/conversations/{conversation_id}/messages",
        json={"text": "Yes, please"},
    ).status_code == 200
    reply = client.post(
        f"/api/ops/conversations/{conversation_id}/ops-reply",
        json={"text": "A team member is reviewing your delivery."},
    )
    assert reply.status_code == 200
    detail = client.get(f"/api/ops/conversations/{conversation_id}").json()
    assert [message["role"] for message in detail["messages"]] == ["customer", "ops"]
    assert any(event["event_type"] == "HUMAN_TAKEOVER" for event in detail["shipment_events"])
    assert any(event["event_type"] == "OPS_REPLY_SENT" for event in detail["shipment_events"])


def test_manual_reattempt_uses_tms_client_and_records_timeline(
    ops_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, factory = ops_client
    conversation_id = _insert_conversation(factory)
    captured: list[tuple[Any, ...]] = []

    async def schedule(*args: Any) -> dict[str, bool]:
        captured.append(args)
        return {"ok": True}

    monkeypatch.setattr(tms_client, "schedule_reattempt", schedule)
    for offset in range(4):
        requested = datetime.now(IST).date() + timedelta(days=offset)
        if requested.weekday() != 6:
            break

    response = client.post(
        f"/api/ops/conversations/{conversation_id}/manual-action",
        json={
            "action": "reattempt",
            "date": requested.isoformat(),
            "slot": "morning",
        },
    )
    assert response.status_code == 200, response.text
    assert captured[0][0:3] == ("ops-test-key", "OPS-AWB-001", requested.isoformat())
    detail = client.get(f"/api/ops/conversations/{conversation_id}").json()
    assert detail["conversation"]["status"] == "RESCHEDULED"
    assert any(
        event["event_type"] == "MANUAL_TMS_WRITE_SUCCEEDED"
        for event in detail["shipment_events"]
    )


def test_brand_updates_are_saved_and_applied(ops_client: Any) -> None:
    client, factory = ops_client
    response = client.put(
        "/api/ops/brands",
        json={
            "brand": "Bewakoof",
            "tone": "Warm, brief, and helpful.",
            "allowed_actions": ["reattempt", "close_politely"],
            "supported_languages": ["en", "hinglish"],
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["tone"] == "Warm, brief, and helpful."
    from backend.brand_config import brand_config_for

    assert brand_config_for("Bewakoof")["tone"] == "Warm, brief, and helpful."
    with factory() as session:
        row = session.scalar(
            select(BrandConfig).where(BrandConfig.brand == "Bewakoof")
        )
        assert row is not None
        assert row.config["tone"] == "Warm, brief, and helpful."


def test_manual_address_override_rejects_malformed_pincode_before_write(
    ops_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, factory = ops_client
    conversation_id = _insert_conversation(factory)
    writes: list[tuple[Any, ...]] = []

    async def update_address(*args: Any) -> dict[str, bool]:
        writes.append(args)
        return {"ok": True}

    monkeypatch.setattr(tms_client, "update_address", update_address)
    response = client.post(
        f"/api/ops/conversations/{conversation_id}/manual-action",
        json={
            "action": "address_update",
            "line1": "Flat 8, Example Road",
            "landmark": "City Library",
            "pincode": "41102",
        },
    )

    assert response.status_code == 422
    assert writes == []


def test_tms_sync_imports_open_ndrs_and_skips_existing(
    ops_client: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, factory = ops_client
    ndr = {
        "ndr_id": "NDR-SYNC-1",
        "awb": "SYNC-AWB-001",
        "brand": "Plum",
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "customer": {"name": "Demo Customer", "preferred_language": "en"},
        "address": {"line1": "Example Road", "city": "Pune"},
    }

    async def open_ndrs(_api_key: str):
        yield ndr

    monkeypatch.setattr(tms_client, "iter_all_open_ndrs", open_ndrs)
    first = client.post("/api/ops/sync-tms")
    second = client.post("/api/ops/sync-tms")

    assert first.status_code == 200, first.text
    assert first.json() == {"created": 1, "existing": 0}
    assert second.status_code == 200, second.text
    assert second.json() == {"created": 0, "existing": 1}
    with factory() as session:
        conversation = session.scalar(
            select(Conversation).where(Conversation.awb == "SYNC-AWB-001")
        )
        assert conversation is not None
        assert conversation.status == "AWAITING_CUSTOMER"


def test_postgres_url_normalization_helper() -> None:
    from backend.db import normalize_database_url

    assert (
        normalize_database_url("postgres://user:pass@host/db")
        == "postgresql+psycopg://user:pass@host/db"
    )
    assert (
        normalize_database_url("postgresql://user:pass@host/db")
        == "postgresql+psycopg://user:pass@host/db"
    )
    assert (
        normalize_database_url("sqlite:///./dellivery.db", on_vercel=False)
        == "sqlite:///./dellivery.db"
    )
    assert (
        normalize_database_url("sqlite:///./dellivery.db", on_vercel=True)
        == "sqlite:////tmp/dellivery.db"
    )
    assert (
        normalize_database_url("sqlite:///:memory:", on_vercel=True)
        == "sqlite:///:memory:"
    )


def test_built_frontend_is_served_from_fastapi_root() -> None:
    if not (Path(__file__).resolve().parents[1] / "frontend" / "dist" / "index.html").is_file():
        pytest.skip("Run npm run build in frontend/ to validate the static mount")
    from backend.main import app

    response = TestClient(app).get("/")
    assert response.status_code == 200
    assert "Dellivery" in response.text
