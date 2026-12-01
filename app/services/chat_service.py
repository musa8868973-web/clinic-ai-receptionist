"""Chat session management.

Keeps one ClinicBot instance per browser session, bounded by MAX_SESSIONS
(oldest evicted first) and by SESSION_TTL_SECONDS (idle sessions evicted
when any new request arrives).

This is the only place that creates or destroys ClinicBot instances.
Route handlers call get_or_create_session() and reset_session() only.
"""

from __future__ import annotations

import logging
import time
from collections import OrderedDict

from src.bot_engine import ClinicBot

from app.core.config import MAX_SESSIONS, SESSION_TTL_SECONDS

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# In-memory session store
# ---------------------------------------------------------------------------
# Each entry: session_id → (ClinicBot, last_access_timestamp)
_sessions: OrderedDict[str, tuple[ClinicBot, float]] = OrderedDict()


def _evict_expired() -> None:
    """Remove sessions that have been idle longer than SESSION_TTL_SECONDS."""
    cutoff = time.monotonic() - SESSION_TTL_SECONDS
    expired = [sid for sid, (_, last) in _sessions.items() if last < cutoff]
    for sid in expired:
        del _sessions[sid]
        logger.debug("Evicted expired session %s", sid)


def _evict_oldest_if_full() -> None:
    """Drop the LRU session when the store is at capacity."""
    while len(_sessions) >= MAX_SESSIONS:
        evicted_id, _ = _sessions.popitem(last=False)
        logger.debug("Evicted oldest session %s (store full)", evicted_id)


def get_or_create_session(session_id: str) -> ClinicBot:
    """Return the existing bot for this session, or create a new one."""
    _evict_expired()

    now = time.monotonic()
    if session_id in _sessions:
        bot, _ = _sessions[session_id]
        _sessions[session_id] = (bot, now)
        _sessions.move_to_end(session_id)
        return bot

    # New session.
    _evict_oldest_if_full()
    bot = ClinicBot()
    _sessions[session_id] = (bot, now)
    logger.debug("Created session %s (total: %d)", session_id, len(_sessions))
    return bot


def reset_session(session_id: str) -> None:
    """Clear the conversation history for a session, if it exists."""
    if session_id in _sessions:
        bot, _ = _sessions[session_id]
        bot.reset()
        _sessions[session_id] = (bot, time.monotonic())
        logger.debug("Reset session %s", session_id)
