"""Integration tests for the FastAPI server — runs without blocking on ASGI lifespan.

Run:  python tests/test_server.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv()

results: list[tuple[str, bool, str]] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    results.append((label, condition, detail))
    status = "PASS" if condition else "FAIL"
    print(f"  [{status}] {label}" + (f" — {detail}" if detail else ""))


print("\n=== Schema Validation Tests ===")
from pydantic import ValidationError
from app.api.schemas import ChatRequest, ResetRequest, HealthResponse

r = ChatRequest(session_id="abc12345", message="Hello")
check("Valid ChatRequest accepted", r.session_id == "abc12345")

try:
    ChatRequest(session_id="ab", message="hi")
    check("Short session_id rejected", False)
except ValidationError:
    check("Short session_id rejected", True)

try:
    ChatRequest(session_id="../../etc/passwd12", message="hi")
    check("Path-traversal session_id rejected", False)
except ValidationError:
    check("Path-traversal session_id rejected", True)

try:
    ChatRequest(session_id="valid1234", message="")
    check("Empty message rejected", False)
except ValidationError:
    check("Empty message rejected", True)

try:
    ChatRequest(session_id="valid1234", message="x" * 1001)
    check("Oversized message rejected", False)
except ValidationError:
    check("Oversized message rejected", True)


print("\n=== Rate Limiter Tests ===")
from app.core.middleware import _limiter

# Reset by creating a fresh one
from app.core.middleware import _RateLimiter
test_limiter = _RateLimiter(max_requests=3, window_seconds=60)
check("1st request allowed", test_limiter.is_allowed("10.0.0.1"))
check("2nd request allowed", test_limiter.is_allowed("10.0.0.1"))
check("3rd request allowed", test_limiter.is_allowed("10.0.0.1"))
check("4th request blocked (over limit)", not test_limiter.is_allowed("10.0.0.1"))
check("Different IP still allowed", test_limiter.is_allowed("10.0.0.2"))


print("\n=== Tool Argument Validation Tests ===")
import json
from src.bot_engine import run_tool

r = json.loads(run_tool("delete_all_events", "{}"))
check("Unknown tool rejected", "error" in r, r.get("error", ""))

r = json.loads(run_tool("check_available_slots", json.dumps({"date": "2026-12-05", "hack": "x"})))
check("Extra kwarg rejected (prompt-injection defence)", "error" in r, r.get("error", ""))

r = json.loads(run_tool("check_available_slots", json.dumps({"date": "not-a-date"})))
check("Invalid date format rejected", "error" in r, r.get("error", ""))

r = json.loads(run_tool("book_appointment", json.dumps({"patient_name": "X", "date": "2026-12-05", "time": "09:00"})))
check("Patient name too short rejected", "error" in r, r.get("error", ""))

r = json.loads(run_tool("book_appointment", json.dumps({"patient_name": "Ali Khan", "date": "2026-12-05", "time": "9am"})))
check("Invalid time format rejected", "error" in r, r.get("error", ""))


print("\n=== Calendar / FAQ Tests ===")
from src.calendar_agent import check_available_slots, book_appointment, describe_schedule, is_mock
from src.faq_handler import FAQHandler

check("is_mock() returns bool", isinstance(is_mock(), bool))
check("describe_schedule() non-empty", len(describe_schedule()) > 10)

faq = FAQHandler()
check("FAQ loads sections", len(faq.sections) > 0)
ctx = faq.get_context("What are your hours?")
check("FAQ get_context non-empty", len(ctx) > 0)

slots = check_available_slots("2026-12-05")
check("check_available_slots returns dict", isinstance(slots, dict))
check("check_available_slots has available_slots key", "available_slots" in slots)


print("\n=== Session Service Tests ===")
from app.services.chat_service import get_or_create_session, reset_session

bot_a = get_or_create_session("sess-aaa111")
bot_b = get_or_create_session("sess-aaa111")
check("Same session_id returns same bot", bot_a is bot_b)

bot_c = get_or_create_session("sess-bbb222")
check("Different session_id returns different bot", bot_a is not bot_c)

reset_session("sess-aaa111")
check("Reset clears history", len(bot_a.history) == 0)

reset_session("nonexistent-xyz999")  # must not raise
check("Reset nonexistent session is safe", True)


print("\n=== Config Tests ===")
from app.core.config import (
    get_llm_model, get_host, get_port,
    is_mock_calendar, get_slot_minutes, get_working_days,
)
check("get_llm_model() non-empty", len(get_llm_model()) > 0)
check("get_host() is a string", isinstance(get_host(), str))
check("get_port() is an int", isinstance(get_port(), int))
check("is_mock_calendar() is a bool", isinstance(is_mock_calendar(), bool))
check("get_slot_minutes() > 0", get_slot_minutes() > 0)
check("get_working_days() is frozenset", isinstance(get_working_days(), frozenset))


print("\n=== Route Import Test ===")
from app.api.routes import router
check("router has /api/health", any(r.path == "/api/health" for r in router.routes))
check("router has /api/chat", any(r.path == "/api/chat" for r in router.routes))
check("router has /api/reset", any(r.path == "/api/reset" for r in router.routes))


print()
passed = sum(1 for _, ok, _ in results if ok)
failed = sum(1 for _, ok, _ in results if not ok)
print(f"{'='*50}")
print(f"Results: {passed} passed, {failed} failed out of {len(results)} tests.")
if failed:
    print("\nFailed tests:")
    for label, ok, detail in results:
        if not ok:
            print(f"  FAIL: {label} {detail}")
    sys.exit(1)
else:
    print("All tests passed!")
