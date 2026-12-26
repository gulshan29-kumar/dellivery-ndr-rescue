from contextlib import asynccontextmanager
from collections.abc import AsyncGenerator
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from backend.agent import Agent
from backend.config import settings
from backend.db import init_db
from backend.routes_eval import create_eval_router
from backend.routes_ops import create_ops_router
from backend.safety import PIIRedactionFilter
from backend.tms_client import close_default_client


agent = Agent()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    init_db()
    pii_filter = PIIRedactionFilter()
    for handler in logging.getLogger().handlers:
        handler.addFilter(pii_filter)
    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        for handler in logging.getLogger(logger_name).handlers:
            handler.addFilter(pii_filter)
    try:
        yield
    finally:
        await close_default_client()
        await agent.aclose()


app = FastAPI(title="Dellivery NDR Rescue", lifespan=lifespan)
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
if frontend_dist.is_dir():
    app.mount(
        "/",
        StaticFiles(directory=frontend_dist, html=True),
        name="frontend",
    )
