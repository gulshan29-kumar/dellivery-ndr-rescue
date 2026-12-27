from contextlib import asynccontextmanager
from collections.abc import AsyncGenerator
import logging
import os
from pathlib import Path
import threading

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

from backend.agent import Agent
from backend.config import settings
from backend.db import init_db
from backend.routes_eval import create_eval_router
from backend.routes_ops import create_ops_router
from backend.safety import PIIRedactionFilter
from backend.tms_client import close_default_client


agent = Agent()
_init_lock = threading.Lock()
_db_initialized = False
_logging_configured = False


def _configure_logging() -> None:
    global _logging_configured
    if _logging_configured:
        return
    pii_filter = PIIRedactionFilter()
    for handler in logging.getLogger().handlers:
        handler.addFilter(pii_filter)
    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        for handler in logging.getLogger(logger_name).handlers:
            handler.addFilter(pii_filter)
    _logging_configured = True


def ensure_db_initialized() -> None:
    global _db_initialized
    if _db_initialized:
        return
    with _init_lock:
        if not _db_initialized:
            init_db()
            _db_initialized = True


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    ensure_db_initialized()
    _configure_logging()
    try:
        yield
    finally:
        await close_default_client()
        await agent.aclose()


app = FastAPI(title="Dellivery NDR Rescue", lifespan=lifespan)


@app.middleware("http")
async def init_db_on_first_request(request: Request, call_next):
    if request.url.path != "/health":
        ensure_db_initialized()
        _configure_logging()
    return await call_next(request)


app.include_router(
    create_eval_router(
        enabled=settings.eval_hooks_enabled,
        agent=agent,
    )
)
app.include_router(create_ops_router(agent=agent))


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


frontend_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if not os.getenv("VERCEL") and frontend_dist.is_dir():
    app.mount(
        "/",
        StaticFiles(directory=frontend_dist, html=True),
        name="frontend",
    )
