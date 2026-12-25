from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db import SessionLocal
from backend.models import BrandConfig


BRANDS = (
    "Bewakoof",
    "Bombay Shaving Co",
    "Lenskart Lite",
    "Mamaearth",
    "Plum",
    "Snitch",
    "Sugar Cosmetics",
    "The Souled Store",
    "Wakefit",
    "boAt",
)
SUPPORTED_LANGUAGES = ("en", "hinglish", "hi", "ta")
ALLOWED_ACTIONS = (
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

DEFAULT_BRAND_CONFIG: dict[str, Any] = {
    "tone": "polite, clear, empathetic, and concise",
    "allowed_actions": [
        "close_politely",
        "no_promise",
        "no_reply",
        "opt_out",
        "redirect",
    ],
    "supported_languages": list(SUPPORTED_LANGUAGES),
    "max_reschedule_days": 3,
    "allow_prepaid_switch": False,
}


def brand_config_for(brand: str | None) -> dict[str, Any]:
    if brand not in BRANDS:
        return dict(DEFAULT_BRAND_CONFIG)
    return {
        "tone": "polite, clear, empathetic, and concise",
        "allowed_actions": list(ALLOWED_ACTIONS),
        "supported_languages": list(SUPPORTED_LANGUAGES),
        "max_reschedule_days": 3,
        "allow_prepaid_switch": True,
    }


def seed_brand_configs(session: Session | None = None) -> int:
    """Insert or refresh supported brand settings; caller may provide a transaction."""
    if session is not None:
        _seed(session)
        return len(BRANDS)
    with SessionLocal.begin() as active_session:
        _seed(active_session)
    return len(BRANDS)


def _seed(session: Session) -> None:
    for brand in BRANDS:
        row = session.scalar(select(BrandConfig).where(BrandConfig.brand == brand))
        if row is None:
            session.add(
                BrandConfig(
                    brand=brand,
                    config=brand_config_for(brand),
                    active=True,
                )
            )
