from collections.abc import Generator
from datetime import date, datetime, timedelta
import json
import os
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["DATABASE_URL"] = "sqlite://"

from backend.db import Base
from backend.config import IST
from backend.models import ShipmentEvent, WritebackLedger
from backend.tms_client import TMSClient, _ledger_key, validate_reattempt


@pytest.fixture
def session_factory() -> Generator[sessionmaker[Session], None, None]:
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
def sleeps() -> list[float]:
    return []


def _client(
    session_factory: sessionmaker[Session],
    sleeps: list[float],
    **kwargs: Any,
) -> TMSClient:
    async def record_sleep(delay: float) -> None:
        sleeps.append(delay)

    return TMSClient(
        base_url="https://tms.test",
        session_factory=session_factory,
        requests_per_minute=6000,
        bucket_capacity=6000,
        sleep=record_sleep,
        **kwargs,
    )


@pytest.mark.asyncio
async def test_iter_all_open_ndrs_paginates_until_next_page_is_null(
    session_factory: sessionmaker[Session],
    sleeps: list[float],
) -> None:
    with respx.mock(assert_all_called=True) as router:
        route = router.get("https://tms.test/v1/ndr").mock(
            side_effect=[
                httpx.Response(
                    200,
                    json={"ndrs": [{"ndr_id": "NDR1"}], "next_page": 2},
                ),
                httpx.Response(
                    200,
                    json={"ndrs": [{"ndr_id": "NDR2"}], "next_page": None},
                ),
            ]
        )
        async with _client(session_factory, sleeps) as client:
            results = [event async for event in client.iter_all_open_ndrs("tenant-key")]

    assert results == [{"ndr_id": "NDR1"}, {"ndr_id": "NDR2"}]
    assert route.call_count == 2
    assert [call.request.url.params["page"] for call in route.calls] == ["1", "2"]
    assert all(
        call.request.headers["Authorization"] == "Bearer tenant-key"
        for call in route.calls
    )


@pytest.mark.asyncio
async def test_429_honors_retry_after_and_retries(
    session_factory: sessionmaker[Session],
    sleeps: list[float],
) -> None:
    with respx.mock(assert_all_called=True) as router:
        route = router.get("https://tms.test/v1/ndr").mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": "3"}),
                httpx.Response(200, json={"ndrs": [], "next_page": None}),
            ]
        )
        async with _client(session_factory, sleeps) as client:
            response = await client.list_ndrs("tenant-key")

    assert response["ndrs"] == []
    assert route.call_count == 2
    assert sleeps == [3.0]


@pytest.mark.asyncio
async def test_transient_500_recovers(
    session_factory: sessionmaker[Session],
    sleeps: list[float],
) -> None:
    with respx.mock(assert_all_called=True) as router:
        route = router.get("https://tms.test/v1/ndr").mock(
            side_effect=[
                httpx.Response(500),
                httpx.Response(200, json={"ndrs": [], "next_page": None}),
            ]
        )
        async with _client(session_factory, sleeps) as client:
            response = await client.list_ndrs("tenant-key")

    assert response["next_page"] is None
    assert route.call_count == 2
    assert len(sleeps) == 1


def test_reattempt_rejects_sunday_and_out_of_window_date() -> None:
    friday = date(2026, 12, 25)
    with pytest.raises(ValueError, match="Sunday"):
        validate_reattempt("2026-12-27", "morning", today=friday)
    with pytest.raises(ValueError, match="today through three days"):
        validate_reattempt("2026-12-29", "afternoon", today=friday)


@pytest.mark.asyncio
async def test_pincode_cache_avoids_second_request(
    session_factory: sessionmaker[Session],
    sleeps: list[float],
) -> None:
    with respx.mock(assert_all_called=True) as router:
        route = router.get("https://tms.test/v1/pincodes/560038").mock(
            return_value=httpx.Response(200, json={"serviceable": True})
        )
        async with _client(session_factory, sleeps) as client:
            first = await client.check_pincode("tenant-key", "560038")
            second = await client.check_pincode("tenant-key", "560038")

    assert first == second == {"serviceable": True}
    assert route.call_count == 1


@pytest.mark.asyncio
async def test_update_address_uses_exact_tms_payload_and_rejects_bad_pincode(
    session_factory: sessionmaker[Session],
    sleeps: list[float],
) -> None:
    async with _client(session_factory, sleeps) as client:
        with pytest.raises(ValueError, match="six digits"):
            await client.update_address(
                "tenant-key",
                "DLVSAMPLE100000",
                "Flat 302",
                "SBI ATM",
                "Bengaluru",
                "56003",
            )

        with respx.mock(assert_all_called=True) as router:
            route = router.post(
                "https://tms.test/v1/shipments/DLVSAMPLE100000/address"
            ).mock(return_value=httpx.Response(200, json={"updated": True}))
            result = await client.update_address(
                "tenant-key",
                "DLVSAMPLE100000",
                "Flat 302",
                "SBI ATM",
                "Bengaluru",
                "560038",
            )

    assert result == {"updated": True}
    assert json.loads(route.calls[0].request.read()) == {
        "line1": "Flat 302",
        "landmark": "SBI ATM",
        "city": "Bengaluru",
        "pincode": "560038",
    }
    assert route.calls[0].request.headers["Idempotency-Key"]


@pytest.mark.asyncio
async def test_rate_limit_buckets_are_per_api_key(
    session_factory: sessionmaker[Session],
) -> None:
    now = [0.0]
    delays: list[float] = []

    async def advance_time(delay: float) -> None:
        delays.append(delay)
        now[0] += delay

    client = TMSClient(
        base_url="https://tms.test",
        session_factory=session_factory,
        requests_per_minute=25,
        bucket_capacity=1,
        clock=lambda: now[0],
        sleep=advance_time,
    )
    with respx.mock(assert_all_called=True) as router:
        route = router.get("https://tms.test/v1/ndr").mock(
            return_value=httpx.Response(200, json={"ndrs": [], "next_page": None})
        )
        async with client:
            await client.list_ndrs("key-one")
            await client.list_ndrs("key-one")
            await client.list_ndrs("key-two")

    assert delays == [pytest.approx(60 / 25)]
    assert [
        call.request.headers["Authorization"] for call in route.calls
    ] == ["Bearer key-one", "Bearer key-one", "Bearer key-two"]


@pytest.mark.asyncio
async def test_lost_reattempt_response_reconciles_without_resending(
    session_factory: sessionmaker[Session],
    sleeps: list[float],
) -> None:
    awb = "DLVSAMPLE100000"
    requested_date = datetime.now(IST).date()
    for offset in range(4):
        candidate = requested_date + timedelta(days=offset)
        if candidate.weekday() != 6:
            requested_date = candidate
            break
    requested_date_text = requested_date.isoformat()
    applied: dict[str, Any] = {}

    async def apply_then_drop(request: httpx.Request) -> httpx.Response:
        applied.update(json.loads(request.content))
        applied.update({"date": requested_date_text, "slot": "morning"})
        raise httpx.ReadTimeout("response dropped after applying write", request=request)

    def shipment_state(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer tenant-key"
        return httpx.Response(
            200,
            json={"awb": awb, "timeline": [{"date": applied["date"], "slot": applied["slot"]}]},
        )

    with respx.mock(assert_all_called=True) as router:
        write_route = router.post(
            f"https://tms.test/v1/shipments/{awb}/reattempt"
        ).mock(side_effect=apply_then_drop)
        read_route = router.get(
            f"https://tms.test/v1/shipments/{awb}"
        ).mock(side_effect=shipment_state)
        async with _client(session_factory, sleeps) as client:
            result = await client.schedule_reattempt(
                "tenant-key",
                awb,
                requested_date_text,
                "morning",
                "Customer confirmed",
            )
            skipped_result = await client.schedule_reattempt(
                "tenant-key",
                awb,
                requested_date_text,
                "morning",
                "Customer confirmed",
            )

    assert result["timeline"][0]["date"] == requested_date_text
    assert skipped_result == result
    assert write_route.call_count == 1
    assert read_route.call_count == 1
    assert write_route.calls[0].request.headers["Idempotency-Key"]
    with session_factory() as session:
        ledger = session.scalar(select(WritebackLedger))
        events = session.scalars(select(ShipmentEvent)).all()
    assert ledger is not None
    assert ledger.status == "applied"
    assert ledger.response == result
    assert [event.event_type for event in events] == ["TMS_RECONCILED"]


@pytest.mark.asyncio
async def test_pending_ledger_reconciles_before_a_later_retry(
    session_factory: sessionmaker[Session],
    sleeps: list[float],
) -> None:
    awb = "DLVSAMPLE100001"
    requested_day = datetime.now(IST).date()
    while requested_day.weekday() == 6:
        requested_day += timedelta(days=1)
    payload = {
        "date": requested_day.isoformat(),
        "slot": "morning",
        "note": "Confirmed",
    }
    key = _ledger_key(awb, "reattempt", payload)
    with session_factory() as session:
        session.add(
            WritebackLedger(
                idempotency_key=key,
                awb=awb,
                action="reattempt",
                canonical_payload=payload,
                status="pending",
            )
        )
        session.commit()

    with respx.mock(assert_all_called=True) as router:
        read_route = router.get(
            f"https://tms.test/v1/shipments/{awb}"
        ).mock(
            return_value=httpx.Response(
                200,
                json={
                    "awb": awb,
                    "timeline": [{"date": payload["date"], "slot": payload["slot"]}],
                },
            )
        )
        async with _client(session_factory, sleeps) as client:
            await client.schedule_reattempt(
                "tenant-key",
                awb,
                payload["date"],
                payload["slot"],
                payload["note"],
            )

    assert read_route.call_count == 1
    with session_factory() as session:
        ledger = session.scalar(select(WritebackLedger))
        events = session.scalars(select(ShipmentEvent)).all()
    assert ledger is not None and ledger.status == "applied"
    assert [event.event_type for event in events] == ["TMS_RECONCILED"]
