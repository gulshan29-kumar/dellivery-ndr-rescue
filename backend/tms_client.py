import asyncio
import copy
import hashlib
import json
import random
import re
import time
from collections.abc import AsyncIterator, Callable
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import quote

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from backend.config import IST, settings
from backend.db import SessionLocal
from backend.models import ShipmentEvent, WritebackLedger


class TMSClientError(RuntimeError):
    """Raised when the TMS response cannot be interpreted safely."""


class AsyncTokenBucket:
    def __init__(
        self,
        requests_per_minute: float = 25,
        *,
        capacity: float | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Any] = asyncio.sleep,
    ) -> None:
        if requests_per_minute <= 0:
            raise ValueError("requests_per_minute must be positive")
        self.rate = min(requests_per_minute, 25) / 60
        self.capacity = min(
            capacity if capacity is not None else requests_per_minute,
            25,
        )
        if self.capacity <= 0:
            raise ValueError("capacity must be positive")
        self.tokens = self.capacity
        self.clock = clock
        self.sleep = sleep
        self.updated_at = clock()
        self.lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self.lock:
            while True:
                now = self.clock()
                self.tokens = min(
                    self.capacity,
                    self.tokens + (now - self.updated_at) * self.rate,
                )
                self.updated_at = now
                if self.tokens >= 1:
                    self.tokens -= 1
                    return
                await self.sleep((1 - self.tokens) / self.rate)


def validate_reattempt(
    date_value: str,
    slot: str,
    *,
    today: date | None = None,
) -> date:
    try:
        requested = date.fromisoformat(date_value)
    except ValueError as exc:
        raise ValueError("date must be a valid YYYY-MM-DD date") from exc
    if requested.isoformat() != date_value:
        raise ValueError("date must use YYYY-MM-DD format")
    current_day = today or datetime.now(IST).date()
    if requested < current_day or requested > current_day + timedelta(days=3):
        raise ValueError("date must be today through three days ahead in IST")
    if requested.weekday() == 6:
        raise ValueError("reattempts cannot be scheduled on Sunday")
    if slot not in {"morning", "afternoon", "evening"}:
        raise ValueError("slot must be morning, afternoon, or evening")
    return requested


def _canonical_payload(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _ledger_key(awb: str, action: str, payload: dict[str, Any]) -> str:
    raw = awb + action + _canonical_payload(payload)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _retry_after_seconds(value: str | None, now: datetime | None = None) -> float | None:
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        return max(0.0, (retry_at - current).total_seconds())


def _json_or_empty(response: httpx.Response) -> dict[str, Any]:
    if response.status_code == 204 or not response.content:
        return {}
    body = response.json()
    return body if isinstance(body, dict) else {"data": body}


def _page_events(page: dict[str, Any]) -> list[dict[str, Any]]:
    for key in ("ndrs", "items", "data"):
        value = page.get(key)
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            for nested_key in ("ndrs", "items"):
                nested_value = value.get(nested_key)
                if isinstance(nested_value, list):
                    return nested_value
    raise TMSClientError("NDR page did not contain an event list")


def _walk_mappings(value: Any) -> list[dict[str, Any]]:
    mappings: list[dict[str, Any]] = []
    if isinstance(value, dict):
        mappings.append(value)
        for nested in value.values():
            mappings.extend(_walk_mappings(nested))
    elif isinstance(value, list):
        for nested in value:
            mappings.extend(_walk_mappings(nested))
    return mappings


def _shipment_reflects(
    action: str,
    payload: dict[str, Any],
    shipment: dict[str, Any],
) -> bool:
    mappings = _walk_mappings(shipment)
    if action == "reattempt":
        keys = ("date", "slot")
    elif action == "address_update":
        keys = ("line1", "landmark", "city", "pincode")
    elif action == "prepaid":
        keys = ("mode",)
    elif action == "rto":
        keys = ("reason",)
    else:
        markers = {"opted_out", "opt-out", "opt_out", "unsubscribed"}
        return any(
            isinstance(value, str) and value.casefold() in markers
            for mapping in mappings
            for key, value in mapping.items()
            if key.casefold() in {"status", "action", "event", "event_type"}
        )
    expected = {key: payload[key] for key in keys}
    if action == "prepaid":
        return any(
            mapping.get("payment_mode") == "prepaid"
            or mapping.get("mode") == "prepaid"
            for mapping in mappings
        )
    return any(all(mapping.get(key) == value for key, value in expected.items()) for mapping in mappings)


class TMSClient:
    def __init__(
        self,
        *,
        base_url: str | None = None,
        http_client: httpx.AsyncClient | None = None,
        session_factory: sessionmaker[Session] = SessionLocal,
        requests_per_minute: float = 25,
        bucket_capacity: float | None = None,
        max_retries: int = 3,
        base_backoff: float = 0.5,
        max_backoff: float = 8.0,
        pincode_cache_ttl: float = 300,
        sleep: Callable[[float], Any] = asyncio.sleep,
        random_uniform: Callable[[float, float], float] = random.uniform,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.base_url = (base_url or settings.tms_base_url).rstrip("/")
        self.http = http_client or httpx.AsyncClient(base_url=self.base_url, timeout=15)
        self._owns_http = http_client is None
        self.session_factory = session_factory
        self.requests_per_minute = requests_per_minute
        self.bucket_capacity = bucket_capacity
        self.max_retries = max_retries
        self.base_backoff = base_backoff
        self.max_backoff = max_backoff
        self.pincode_cache_ttl = pincode_cache_ttl
        self.sleep = sleep
        self.random_uniform = random_uniform
        self.clock = clock
        self._buckets: dict[str, AsyncTokenBucket] = {}
        self._pincode_cache: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}

    async def aclose(self) -> None:
        if self._owns_http:
            await self.http.aclose()

    async def __aenter__(self) -> "TMSClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    def _bucket(self, api_key: str) -> AsyncTokenBucket:
        bucket = self._buckets.get(api_key)
        if bucket is None:
            bucket = AsyncTokenBucket(
                self.requests_per_minute,
                capacity=self.bucket_capacity,
                clock=self.clock,
                sleep=self.sleep,
            )
            self._buckets[api_key] = bucket
        return bucket

    def _auth_headers(self, api_key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {api_key}"}

    async def _request_once(
        self,
        method: str,
        path: str,
        api_key: str,
        **kwargs: Any,
    ) -> httpx.Response:
        await self._bucket(api_key).acquire()
        headers = dict(kwargs.pop("headers", {}))
        headers.update(self._auth_headers(api_key))
        return await self.http.request(method, path, headers=headers, **kwargs)

    def _backoff(self, retry_index: int, retry_after: str | None = None) -> float:
        cap = min(self.max_backoff, self.base_backoff * (2**retry_index))
        jitter = self.random_uniform(0.0, cap)
        server_delay = _retry_after_seconds(retry_after)
        return max(jitter, server_delay or 0.0)

    async def _request_json(
        self,
        method: str,
        path: str,
        api_key: str,
        **kwargs: Any,
    ) -> dict[str, Any]:
        for attempt in range(self.max_retries + 1):
            try:
                response = await self._request_once(method, path, api_key, **kwargs)
            except httpx.TransportError:
                if attempt >= self.max_retries:
                    raise
                await self.sleep(self._backoff(attempt))
                continue
            if response.status_code == 429 or response.is_server_error:
                if attempt >= self.max_retries:
                    response.raise_for_status()
                await self.sleep(
                    self._backoff(
                        attempt,
                        response.headers.get("Retry-After")
                        if response.status_code == 429
                        else None,
                    )
                )
                continue
            response.raise_for_status()
            return _json_or_empty(response)
        raise TMSClientError("TMS request retries exhausted")

    async def list_ndrs(
        self,
        api_key: str,
        status: str = "open",
        page: int = 1,
        per_page: int = 50,
    ) -> dict[str, Any]:
        return await self._request_json(
            "GET",
            "/v1/ndr",
            api_key,
            params={"status": status, "page": page, "per_page": per_page},
        )

    async def get_ndr(self, api_key: str, awb: str) -> dict[str, Any]:
        return await self._request_json(
            "GET",
            "/v1/ndr",
            api_key,
            params={"awb": awb},
        )

    async def iter_all_open_ndrs(self, api_key: str) -> AsyncIterator[dict[str, Any]]:
        page_number = 1
        while True:
            page = await self.list_ndrs(api_key, status="open", page=page_number, per_page=50)
            for event in _page_events(page):
                yield event
            next_page = page.get("next_page")
            if next_page is None:
                return
            page_number = int(next_page)

    async def get_shipment(self, api_key: str, awb: str) -> dict[str, Any]:
        return await self._request_json(
            "GET",
            f"/v1/shipments/{quote(awb, safe='')}",
            api_key,
        )

    async def check_pincode(self, api_key: str, pincode: str) -> dict[str, Any]:
        cache_key = (api_key, pincode)
        cached = self._pincode_cache.get(cache_key)
        if cached is not None:
            expires_at, response = cached
            if expires_at > self.clock():
                return copy.deepcopy(response)
            self._pincode_cache.pop(cache_key, None)
        response = await self._request_json(
            "GET",
            f"/v1/pincodes/{quote(pincode, safe='')}",
            api_key,
        )
        self._pincode_cache[cache_key] = (
            self.clock() + self.pincode_cache_ttl,
            copy.deepcopy(response),
        )
        return response

    def _ledger_read(self, key: str) -> WritebackLedger | None:
        with self.session_factory() as session:
            row = session.scalar(
                select(WritebackLedger).where(WritebackLedger.idempotency_key == key)
            )
            if row is None:
                return None
            session.expunge(row)
            return row

    def _ledger_write(
        self,
        key: str,
        awb: str,
        action: str,
        payload: dict[str, Any],
        status: str,
        response: dict[str, Any] | None = None,
        *,
        reconciled: bool = False,
    ) -> None:
        with self.session_factory() as session:
            row = session.scalar(
                select(WritebackLedger)
                .where(WritebackLedger.idempotency_key == key)
                .with_for_update()
            )
            if row is None:
                row = WritebackLedger(
                    idempotency_key=key,
                    awb=awb,
                    action=action,
                    canonical_payload=payload,
                    status=status,
                    response=response,
                )
                session.add(row)
            else:
                row.status = status
                row.response = response
            if reconciled:
                session.add(
                    ShipmentEvent(
                        awb=awb,
                        event_type="TMS_RECONCILED",
                        details={"action": action, "idempotency_key": key},
                    )
                )
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                existing = session.scalar(
                    select(WritebackLedger).where(
                        WritebackLedger.idempotency_key == key
                    )
                )
                if existing is None:
                    raise
                existing.status = status
                existing.response = response
                session.commit()

    async def _reconcile_write(
        self,
        api_key: str,
        awb: str,
        action: str,
        payload: dict[str, Any],
        key: str,
    ) -> dict[str, Any] | None:
        shipment = await self.get_shipment(api_key, awb)
        if not _shipment_reflects(action, payload, shipment):
            return None
        self._ledger_write(
            key,
            awb,
            action,
            payload,
            "applied",
            shipment,
            reconciled=True,
        )
        return shipment

    async def _write(
        self,
        api_key: str,
        awb: str,
        action: str,
        endpoint: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        key = _ledger_key(awb, action, payload)
        existing = self._ledger_read(key)
        if existing is not None and existing.status == "applied":
            return existing.response or {}
        if existing is not None and existing.status == "pending":
            reconciled = await self._reconcile_write(
                api_key,
                awb,
                action,
                payload,
                key,
            )
            if reconciled is not None:
                return reconciled
        self._ledger_write(key, awb, action, payload, "pending")
        path = f"/v1/shipments/{quote(awb, safe='')}/{endpoint}"
        headers = {"Idempotency-Key": key}

        for attempt in range(self.max_retries + 1):
            try:
                response = await self._request_once(
                    "POST",
                    path,
                    api_key,
                    headers=headers,
                    json=payload,
                )
            except httpx.TransportError:
                reconciled = await self._reconcile_write(
                    api_key,
                    awb,
                    action,
                    payload,
                    key,
                )
                if reconciled is not None:
                    return reconciled
                if attempt >= self.max_retries:
                    raise
                await self.sleep(self._backoff(attempt))
                continue

            if response.status_code == 429:
                if attempt >= self.max_retries:
                    response.raise_for_status()
                await self.sleep(
                    self._backoff(attempt, response.headers.get("Retry-After"))
                )
                continue
            if response.is_server_error:
                reconciled = await self._reconcile_write(
                    api_key,
                    awb,
                    action,
                    payload,
                    key,
                )
                if reconciled is not None:
                    return reconciled
                if attempt >= self.max_retries:
                    response.raise_for_status()
                await self.sleep(self._backoff(attempt))
                continue

            response.raise_for_status()
            body = _json_or_empty(response)
            self._ledger_write(key, awb, action, payload, "applied", body)
            return body

        raise TMSClientError("TMS write retries exhausted")

    async def schedule_reattempt(
        self,
        api_key: str,
        awb: str,
        date: str,
        slot: str,
        note: str,
    ) -> dict[str, Any]:
        validate_reattempt(date, slot)
        return await self._write(
            api_key,
            awb,
            "reattempt",
            "reattempt",
            {"date": date, "slot": slot, "note": note},
        )

    async def update_address(
        self,
        api_key: str,
        awb: str,
        line1: str,
        landmark: str,
        city: str,
        pincode: str,
    ) -> dict[str, Any]:
        if not line1.strip() or not landmark.strip() or not city.strip():
            raise ValueError("line1, landmark, and city are required")
        if re.fullmatch(r"[1-9][0-9]{5}", pincode) is None:
            raise ValueError(
                "pincode must contain exactly six digits and start from 1-9"
            )
        return await self._write(
            api_key,
            awb,
            "address_update",
            "address",
            {
                "line1": line1,
                "landmark": landmark,
                "city": city,
                "pincode": pincode,
            },
        )

    async def switch_to_prepaid(self, api_key: str, awb: str) -> dict[str, Any]:
        return await self._write(
            api_key,
            awb,
            "prepaid",
            "payment-mode",
            {"mode": "prepaid"},
        )

    async def confirm_rto(
        self,
        api_key: str,
        awb: str,
        reason: str,
    ) -> dict[str, Any]:
        return await self._write(api_key, awb, "rto", "rto", {"reason": reason})

    async def opt_out(self, api_key: str, awb: str) -> dict[str, Any]:
        return await self._write(api_key, awb, "opt_out", "opt-out", {})

    async def create_sandbox_ndr(
        self,
        api_key: str,
        reason_code: str,
        language: str,
        customer_name: str,
    ) -> dict[str, Any]:
        return await self._request_json(
            "POST",
            "/v1/sandbox/ndr",
            api_key,
            json={
                "reason_code": reason_code,
                "language": language,
                "customer_name": customer_name,
            },
        )


_default_client = TMSClient()


async def list_ndrs(
    api_key: str,
    status: str = "open",
    page: int = 1,
    per_page: int = 50,
) -> dict[str, Any]:
    return await _default_client.list_ndrs(api_key, status, page, per_page)


async def iter_all_open_ndrs(api_key: str) -> AsyncIterator[dict[str, Any]]:
    async for event in _default_client.iter_all_open_ndrs(api_key):
        yield event


async def get_ndr(api_key: str, awb: str) -> dict[str, Any]:
    return await _default_client.get_ndr(api_key, awb)


async def get_shipment(api_key: str, awb: str) -> dict[str, Any]:
    return await _default_client.get_shipment(api_key, awb)


async def check_pincode(api_key: str, pincode: str) -> dict[str, Any]:
    return await _default_client.check_pincode(api_key, pincode)


async def schedule_reattempt(
    api_key: str,
    awb: str,
    date: str,
    slot: str,
    note: str,
) -> dict[str, Any]:
    return await _default_client.schedule_reattempt(api_key, awb, date, slot, note)


async def update_address(
    api_key: str,
    awb: str,
    line1: str,
    landmark: str,
    city: str,
    pincode: str,
) -> dict[str, Any]:
    return await _default_client.update_address(
        api_key,
        awb,
        line1,
        landmark,
        city,
        pincode,
    )


async def switch_to_prepaid(api_key: str, awb: str) -> dict[str, Any]:
    return await _default_client.switch_to_prepaid(api_key, awb)


async def confirm_rto(api_key: str, awb: str, reason: str) -> dict[str, Any]:
    return await _default_client.confirm_rto(api_key, awb, reason)


async def opt_out(api_key: str, awb: str) -> dict[str, Any]:
    return await _default_client.opt_out(api_key, awb)


async def create_sandbox_ndr(
    api_key: str,
    reason_code: str,
    language: str,
    customer_name: str,
) -> dict[str, Any]:
    return await _default_client.create_sandbox_ndr(
        api_key,
        reason_code,
        language,
        customer_name,
    )


async def close_default_client() -> None:
    await _default_client.aclose()
