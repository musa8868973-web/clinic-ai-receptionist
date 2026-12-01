"""Calendar agent: check free appointment slots and book them.

Two backends, same public interface:
  * Google Calendar  (MOCK_CALENDAR=false)  — real events on your calendar
  * Demo / mock mode (MOCK_CALENDAR=true)   — bookings saved in a local JSON
    file so you can test the whole chat flow without any Google setup.

Public functions (exposed to the LLM as tools):
  * check_available_slots(date: str) -> dict
  * book_appointment(patient_name: str, date: str, time: str) -> dict

All dates are "YYYY-MM-DD"; all times are 24-hour "HH:MM".
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.core.config import (
    get_calendar_id,
    get_clinic_close,
    get_clinic_open,
    get_clinic_timezone,
    get_credentials_path,
    get_max_days_ahead,
    get_mock_bookings_path,
    get_slot_minutes,
    get_token_path,
    get_working_days,
    is_mock_calendar,
)

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/calendar"]

# Prevents two concurrent requests from grabbing the same slot.
_booking_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Settings snapshot
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _Settings:
    """Immutable snapshot of calendar-related settings for one operation."""

    tz: ZoneInfo
    open_time: dt.time
    close_time: dt.time
    slot_minutes: int
    working_days: frozenset[int]
    max_days_ahead: int
    calendar_id: str
    credentials_path: Path
    token_path: Path
    mock: bool
    mock_path: Path


def _parse_time(value: str) -> dt.time:
    """Accept '14:30', '2:30 PM', '2 PM', etc. and return a time object."""
    value = value.strip().upper()
    for fmt in ("%H:%M", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"):
        try:
            return dt.datetime.strptime(value, fmt).time()
        except ValueError:
            continue
    raise ValueError(f"Time '{value}' is not valid. Use 24-hour HH:MM, e.g. 14:30.")


def _parse_date(value: str) -> dt.date:
    try:
        return dt.date.fromisoformat(value.strip())
    except (ValueError, AttributeError):
        raise ValueError(f"Date '{value}' is not valid. Use the format YYYY-MM-DD.") from None


def _load_settings() -> _Settings:
    """Read the current settings from environment variables."""
    return _Settings(
        tz=ZoneInfo(get_clinic_timezone()),
        open_time=_parse_time(get_clinic_open()),
        close_time=_parse_time(get_clinic_close()),
        slot_minutes=get_slot_minutes(),
        working_days=get_working_days(),
        max_days_ahead=get_max_days_ahead(),
        calendar_id=get_calendar_id(),
        credentials_path=get_credentials_path(),
        token_path=get_token_path(),
        mock=is_mock_calendar(),
        mock_path=get_mock_bookings_path(),
    )


# ---------------------------------------------------------------------------
# Public helpers used by bot_engine / server
# ---------------------------------------------------------------------------

def is_mock() -> bool:
    """Return True when running in demo (mock) calendar mode."""
    return is_mock_calendar()


def now_in_clinic_tz() -> dt.datetime:
    """Current datetime in the clinic's configured timezone."""
    return dt.datetime.now(ZoneInfo(get_clinic_timezone()))


def describe_schedule() -> str:
    """One-line schedule summary injected into the LLM system prompt."""
    cfg = _load_settings()
    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    days = ", ".join(day_names[d] for d in sorted(cfg.working_days))
    return (
        f"Bookable days: {days}. "
        f"Hours: {cfg.open_time:%H:%M}–{cfg.close_time:%H:%M} ({cfg.tz.key}). "
        f"Each appointment is {cfg.slot_minutes} minutes. "
        f"Bookings are allowed up to {cfg.max_days_ahead} days ahead."
    )


# ---------------------------------------------------------------------------
# Slot arithmetic
# ---------------------------------------------------------------------------

def _day_slots(day: dt.date, cfg: _Settings) -> list[dt.datetime]:
    """Every possible slot start on a given day, e.g. 09:00, 09:30, …, 16:30."""
    start = dt.datetime.combine(day, cfg.open_time, tzinfo=cfg.tz)
    end = dt.datetime.combine(day, cfg.close_time, tzinfo=cfg.tz)
    step = dt.timedelta(minutes=cfg.slot_minutes)
    slots: list[dt.datetime] = []
    current = start
    while current + step <= end:
        slots.append(current)
        current += step
    return slots


def _overlaps(
    start: dt.datetime,
    end: dt.datetime,
    busy: list[tuple[dt.datetime, dt.datetime]],
) -> bool:
    """True if [start, end) overlaps any busy interval."""
    return any(start < b_end and end > b_start for b_start, b_end in busy)


def _validate_day(day: dt.date, cfg: _Settings) -> str | None:
    """Return an error message if the clinic cannot accept bookings on this day."""
    today = dt.datetime.now(cfg.tz).date()
    if day < today:
        return "That date is in the past. Please choose today or a future date."
    if (day - today).days > cfg.max_days_ahead:
        return f"We can only book up to {cfg.max_days_ahead} days ahead."
    if day.weekday() not in cfg.working_days:
        return f"The clinic is closed on {day:%A}s. Please choose another day."
    return None


# ---------------------------------------------------------------------------
# Mock / demo backend
# ---------------------------------------------------------------------------

def _read_mock_bookings(cfg: _Settings) -> list[dict[str, Any]]:
    if not cfg.mock_path.exists():
        return []
    try:
        raw = cfg.mock_path.read_text(encoding="utf-8")
        data = json.loads(raw)
        if not isinstance(data, list):
            raise ValueError("Expected a JSON array.")
        return data
    except (json.JSONDecodeError, ValueError):
        logger.warning("Mock bookings file is corrupted; starting fresh.")
        return []


# ---------------------------------------------------------------------------
# Google Calendar backend
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _google_service() -> Any:
    """Authenticate with Google once; reuse the connection for the process lifetime.

    The lru_cache is intentionally module-level so credentials are loaded only
    once.  If you need to swap credentials at runtime, restart the process.
    """
    # Deferred imports so demo mode works even without the Google libraries.
    from google.auth.transport.requests import Request  # type: ignore[import-untyped]
    from google.oauth2.credentials import Credentials  # type: ignore[import-untyped]
    from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore[import-untyped]
    from googleapiclient.discovery import build  # type: ignore[import-untyped]

    cfg = _load_settings()
    creds = None

    if cfg.token_path.exists():
        creds = Credentials.from_authorized_user_file(str(cfg.token_path), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not cfg.credentials_path.exists():
                raise FileNotFoundError(
                    f"Google credentials not found at {cfg.credentials_path}. "
                    "Download credentials.json from Google Cloud Console, "
                    "or set MOCK_CALENDAR=true in your .env."
                )
            flow = InstalledAppFlow.from_client_secrets_file(
                str(cfg.credentials_path), SCOPES
            )
            creds = flow.run_local_server(port=0)  # one-time browser sign-in

        try:
            cfg.token_path.write_text(creds.to_json(), encoding="utf-8")
        except OSError as exc:
            logger.warning("Could not persist refreshed Google token: %s", exc)

    return build("calendar", "v3", credentials=creds, cache_discovery=False)


# ---------------------------------------------------------------------------
# Busy-interval resolution
# ---------------------------------------------------------------------------

def _busy_intervals(
    start: dt.datetime,
    end: dt.datetime,
    cfg: _Settings,
) -> list[tuple[dt.datetime, dt.datetime]]:
    """Return all occupied time ranges between *start* and *end*."""
    if cfg.mock:
        return [
            (
                dt.datetime.fromisoformat(b["start"]),
                dt.datetime.fromisoformat(b["end"]),
            )
            for b in _read_mock_bookings(cfg)
            if "start" in b and "end" in b
        ]

    body = {
        "timeMin": start.isoformat(),
        "timeMax": end.isoformat(),
        "timeZone": cfg.tz.key,
        "items": [{"id": cfg.calendar_id}],
    }
    result = _google_service().freebusy().query(body=body).execute()
    calendars = result.get("calendars", {})
    busy_list = (
        calendars.get(cfg.calendar_id)
        or next(iter(calendars.values()), {})
    ).get("busy", [])

    return [
        (
            dt.datetime.fromisoformat(b["start"].replace("Z", "+00:00")).astimezone(cfg.tz),
            dt.datetime.fromisoformat(b["end"].replace("Z", "+00:00")).astimezone(cfg.tz),
        )
        for b in busy_list
    ]


def _free_slots(day: dt.date, cfg: _Settings) -> list[dt.datetime]:
    """Return slots on *day* that are neither busy nor already in the past."""
    slots = _day_slots(day, cfg)
    if not slots:
        return []
    step = dt.timedelta(minutes=cfg.slot_minutes)
    busy = _busy_intervals(slots[0], slots[-1] + step, cfg)
    now = dt.datetime.now(cfg.tz)
    return [s for s in slots if s > now and not _overlaps(s, s + step, busy)]


# ---------------------------------------------------------------------------
# Event creation
# ---------------------------------------------------------------------------

def _create_event(
    patient_name: str,
    start: dt.datetime,
    end: dt.datetime,
    cfg: _Settings,
) -> dict[str, Any]:
    """Write the appointment to the backend and return a dict with its ID/link."""
    if cfg.mock:
        bookings = _read_mock_bookings(cfg)
        bookings.append(
            {
                "patient": patient_name,
                "start": start.isoformat(),
                "end": end.isoformat(),
            }
        )
        cfg.mock_path.parent.mkdir(parents=True, exist_ok=True)
        cfg.mock_path.write_text(json.dumps(bookings, indent=2), encoding="utf-8")
        return {"event_id": f"demo-{len(bookings)}", "event_link": None}

    event = {
        "summary": f"Appointment: {patient_name}",
        "description": f"Booked by the Clinic AI Receptionist for {patient_name}.",
        "start": {"dateTime": start.isoformat(), "timeZone": cfg.tz.key},
        "end": {"dateTime": end.isoformat(), "timeZone": cfg.tz.key},
    }
    created = (
        _google_service()
        .events()
        .insert(calendarId=cfg.calendar_id, body=event)
        .execute()
    )
    return {"event_id": created.get("id"), "event_link": created.get("htmlLink")}


# ---------------------------------------------------------------------------
# Public tool functions (called by bot_engine via TOOL_REGISTRY)
# ---------------------------------------------------------------------------

def check_available_slots(date: str) -> dict[str, Any]:
    """List the free appointment times on *date* (YYYY-MM-DD)."""
    cfg = _load_settings()
    try:
        day = _parse_date(date)
    except ValueError as exc:
        return {"error": str(exc)}

    problem = _validate_day(day, cfg)
    if problem:
        return {"date": day.isoformat(), "available_slots": [], "message": problem}

    free = [s.strftime("%H:%M") for s in _free_slots(day, cfg)]
    return {
        "date": day.isoformat(),
        "weekday": f"{day:%A}",
        "available_slots": free,
        "message": f"{len(free)} slot(s) available." if free else "No free slots on this day.",
    }


def book_appointment(patient_name: str, date: str, time: str) -> dict[str, Any]:
    """Book a slot for *patient_name* on *date* (YYYY-MM-DD) at *time* (HH:MM)."""
    cfg = _load_settings()

    patient_name = (patient_name or "").strip()
    if len(patient_name) < 2:
        return {"success": False, "error": "A valid patient name is required."}

    try:
        day = _parse_date(date)
        start_time = _parse_time(time)
    except ValueError as exc:
        return {"success": False, "error": str(exc)}

    problem = _validate_day(day, cfg)
    if problem:
        return {"success": False, "error": problem}

    start = dt.datetime.combine(day, start_time, tzinfo=cfg.tz)
    end = start + dt.timedelta(minutes=cfg.slot_minutes)

    # Lock + re-check to prevent double-booking under concurrent requests.
    with _booking_lock:
        free = _free_slots(day, cfg)
        if start not in free:
            options = [s.strftime("%H:%M") for s in free]
            return {
                "success": False,
                "error": f"{start:%H:%M} on {day.isoformat()} is not available.",
                "available_slots": options,
            }
        details = _create_event(patient_name, start, end, cfg)

    return {
        "success": True,
        "patient_name": patient_name,
        "date": day.isoformat(),
        "weekday": f"{day:%A}",
        "time": start.strftime("%H:%M"),
        "duration_minutes": cfg.slot_minutes,
        **details,
    }
