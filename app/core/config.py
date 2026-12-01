"""Centralized application configuration.

All settings are read from environment variables (populated by .env via
python-dotenv before this module is imported).  Every other module should
import from here instead of calling os.getenv() directly.
"""

from __future__ import annotations

import os
from pathlib import Path

# Project root is two levels above this file: app/core/config.py → project/
ROOT_DIR: Path = Path(__file__).resolve().parent.parent.parent


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _env(key: str, default: str = "") -> str:
    return os.getenv(key, default).strip()


def _bool_env(key: str, default: bool = False) -> bool:
    return _env(key, "true" if default else "false").lower() in {"1", "true", "yes", "on"}


def _int_env(key: str, default: int) -> int:
    try:
        return int(_env(key, str(default)))
    except ValueError:
        return default


def _resolve_path(value: str) -> Path:
    """Return an absolute path; relative values are anchored to ROOT_DIR."""
    p = Path(value)
    return p if p.is_absolute() else ROOT_DIR / p


# ---------------------------------------------------------------------------
# LLM / AI provider
# ---------------------------------------------------------------------------

def get_llm_api_key() -> str:
    return _env("OPENAI_API_KEY")


def get_llm_base_url() -> str | None:
    url = _env("OPENAI_BASE_URL")
    return url or None


def get_llm_model() -> str:
    return _env("LLM_MODEL", "gpt-4o-mini")


# ---------------------------------------------------------------------------
# Calendar
# ---------------------------------------------------------------------------

def is_mock_calendar() -> bool:
    return _bool_env("MOCK_CALENDAR", default=True)


def get_calendar_id() -> str:
    return _env("GOOGLE_CALENDAR_ID", "primary")


def get_credentials_path() -> Path:
    return _resolve_path(_env("GOOGLE_CREDENTIALS_FILE", "credentials.json"))


def get_token_path() -> Path:
    return _resolve_path(_env("GOOGLE_TOKEN_FILE", "token.json"))


def is_vercel() -> bool:
    return bool(_env("VERCEL"))


def get_mock_bookings_path() -> Path:
    raw = _env("MOCK_BOOKINGS_FILE", "data/mock_bookings.json")
    p = Path(raw)
    if p.is_absolute():
        return p
    if is_vercel():
        return Path("/tmp") / p.name
    return ROOT_DIR / p


# ---------------------------------------------------------------------------
# Clinic schedule
# ---------------------------------------------------------------------------

def get_clinic_timezone() -> str:
    return _env("CLINIC_TIMEZONE", "UTC")


def get_clinic_open() -> str:
    return _env("CLINIC_OPEN", "09:00")


def get_clinic_close() -> str:
    return _env("CLINIC_CLOSE", "17:00")


def get_slot_minutes() -> int:
    return _int_env("SLOT_MINUTES", 30)


def get_working_days() -> frozenset[int]:
    raw = _env("WORKING_DAYS", "0,1,2,3,4,5")
    return frozenset(int(d) for d in raw.split(",") if d.strip().isdigit())


def get_max_days_ahead() -> int:
    return _int_env("MAX_DAYS_AHEAD", 60)


# ---------------------------------------------------------------------------
# Web server
# ---------------------------------------------------------------------------

def get_host() -> str:
    return _env("HOST", "127.0.0.1")


def get_port() -> int:
    return _int_env("PORT", 8000)


# ---------------------------------------------------------------------------
# Web server session limits
# ---------------------------------------------------------------------------

MAX_SESSIONS: int = 200          # maximum concurrent browser sessions kept in memory
SESSION_TTL_SECONDS: int = 3600  # idle sessions are evicted after this many seconds


# ---------------------------------------------------------------------------
# API safety limits
# ---------------------------------------------------------------------------

MAX_MESSAGE_BYTES: int = 4_096   # hard ceiling on raw request body size
RATE_LIMIT_REQUESTS: int = 30    # max requests per window per IP
RATE_LIMIT_WINDOW_SECONDS: int = 60
