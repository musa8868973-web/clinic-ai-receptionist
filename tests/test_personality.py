"""Personality & conversation quality tests for the upgraded system prompt.

These tests verify what the system prompt TELLS the LLM to do, not the
LLM's actual runtime output (which would require a live API key and would
be non-deterministic). They confirm:
  - The prompt contains every required behaviour rule.
  - The prompt handles all specified language signals.
  - All existing security and calendar infrastructure is unaffected.
  - The ClinicBot builds correctly with the new prompt.

Run:  python tests/test_personality.py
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


# ---------------------------------------------------------------------------
# Pull the rendered system prompt to inspect it
# ---------------------------------------------------------------------------
from src.bot_engine import _build_system_prompt, BotError, TOOLS, run_tool, MAX_TOOL_ROUNDS
from src.faq_handler import FAQHandler

faq = FAQHandler()
prompt = _build_system_prompt(faq.get_context())


# ---------------------------------------------------------------------------
# 1. Personality rules are present in the prompt
# ---------------------------------------------------------------------------
print("\n=== Personality Rules in Prompt ===")

check("Prompt has receptionist name 'Zara'",
      "Zara" in prompt)
check("Prompt has warmth instruction",
      "warm" in prompt.lower() or "caring" in prompt.lower())
check("Prompt forbids robotic phrases",
      "Please provide the required parameters" in prompt)
check("Prompt instructs empathy",
      "empathy" in prompt.lower() or "worried" in prompt.lower() or "anxious" in prompt.lower())
check("Prompt has concise-reply rule (1–4 sentences)",
      "1–4 sentences" in prompt or "1-4 sentences" in prompt)
check("Prompt restricts emoji overuse",
      "sparingly" in prompt)
check("Prompt forbids medical advice",
      "medical advice" in prompt.lower())
check("Prompt references emergency line",
      "emergency" in prompt.lower())


# ---------------------------------------------------------------------------
# 2. Language / Roman Urdu support is present
# ---------------------------------------------------------------------------
print("\n=== Language & Roman Urdu Rules in Prompt ===")

check("Prompt detects patient language",
      "detect" in prompt.lower() or "patient's language" in prompt.lower())
check("Prompt supports Roman Urdu",
      "Roman Urdu" in prompt)
check("Prompt supports mixed English + Roman Urdu",
      "mixed" in prompt.lower())
check("Prompt handles 'Assalam o Alaikum'",
      "Assalam" in prompt)
check("Prompt handles 'Wa Alaikum Assalam'",
      "Wa Alaikum" in prompt)
check("Prompt handles AoA / AOA greeting",
      "AOA" in prompt or "AoA" in prompt)
check("Prompt understands mujhe/mujhy spelling variants",
      "mujhy" in prompt or "mujhe" in prompt)
check("Prompt understands kal = tomorrow",
      "kal" in prompt)
check("Prompt understands parson = day after tomorrow",
      "parson" in prompt)
check("Prompt says NO Urdu script",
      "نستعلیق" in prompt or "Urdu script" in prompt)
check("Prompt uses Bilkul for Roman Urdu transitions",
      "Bilkul" in prompt)


# ---------------------------------------------------------------------------
# 3. Conversation flow rules are present
# ---------------------------------------------------------------------------
print("\n=== Conversation Flow Rules in Prompt ===")

check("Prompt says ask ONE question at a time",
      "one" in prompt.lower() and "at a time" in prompt.lower())
check("Prompt says never repeat the welcome greeting",
      "repeat" in prompt.lower() or "Do NOT repeat" in prompt)
check("Prompt says remember already-given info",
      "already" in prompt.lower() and "ask" in prompt.lower())
check("Prompt has booking flow steps (a–j)",
      "check_available_slots" in prompt)
check("Prompt requires explicit confirmation before booking",
      "haan" in prompt or "theek hai" in prompt)
check("Prompt says 10 mins early arrival tip",
      "10 mins" in prompt or "10 minutes early" in prompt)


# ---------------------------------------------------------------------------
# 4. Greeting and small-talk handling
# ---------------------------------------------------------------------------
print("\n=== Greeting & Small-Talk Handling ===")

check("Prompt handles 'How are you?'",
      "How are you" in prompt)
check("Prompt handles thanks graciously",
      "welcome" in prompt.lower() and "pleasure" in prompt.lower())
check("Prompt handles off-topic gently and redirects",
      "redirect" in prompt.lower() or "outside my area" in prompt.lower())
check("Prompt never becomes rude to off-topic messages",
      "rude" in prompt.lower() or "cold" in prompt.lower())


# ---------------------------------------------------------------------------
# 5. Tool security is unaffected by the prompt change
# ---------------------------------------------------------------------------
print("\n=== Tool Security (Unchanged) ===")

import json

r = json.loads(run_tool("delete_all_events", "{}"))
check("Unknown tool still rejected", "error" in r)

r = json.loads(run_tool("check_available_slots",
                         json.dumps({"date": "2026-12-05", "inject": "evil"})))
check("Extra arg still rejected", "error" in r)

r = json.loads(run_tool("check_available_slots",
                         json.dumps({"date": "not-a-date"})))
check("Bad date still rejected", "error" in r)

r = json.loads(run_tool("check_available_slots",
                         json.dumps({"date": "2026-12-05"})))
check("Valid slot check still works", "available_slots" in r)

r = json.loads(run_tool("book_appointment",
                         json.dumps({"patient_name": "X", "date": "2026-12-05", "time": "09:00"})))
check("Short patient name still rejected", "error" in r)


# ---------------------------------------------------------------------------
# 6. TOOLS schema still correct
# ---------------------------------------------------------------------------
print("\n=== Tool Schema Integrity ===")

tool_names = {t["function"]["name"] for t in TOOLS}
check("check_available_slots tool present", "check_available_slots" in tool_names)
check("book_appointment tool present", "book_appointment" in tool_names)
check("No unexpected tools added", len(TOOLS) == 2)

for tool in TOOLS:
    fn = tool["function"]
    check(f"{fn['name']} has additionalProperties=False",
          fn["parameters"].get("additionalProperties") is False)


# ---------------------------------------------------------------------------
# 7. Temperature change is in range
# ---------------------------------------------------------------------------
print("\n=== ClinicBot Config ===")

import ast, pathlib

bot_source = pathlib.Path("src/bot_engine.py").read_text(encoding="utf-8")
# Check temperature value
check("Temperature set to 0.4 (warmer, more natural)",
      "temperature=0.4" in bot_source)
check("MAX_TOOL_ROUNDS is 5",
      "MAX_TOOL_ROUNDS: int = 5" in bot_source)
check("MAX_HISTORY is 24",
      "MAX_HISTORY: int = 24" in bot_source)


# ---------------------------------------------------------------------------
# 8. Frontend changes
# ---------------------------------------------------------------------------
print("\n=== Frontend Changes ===")

app_js = pathlib.Path("frontend/app.js").read_text(encoding="utf-8")
index_html = pathlib.Path("frontend/index.html").read_text(encoding="utf-8")

check("Welcome message is warmer (Green Valley mentioned)",
      "Green Valley" in app_js)
check("Roman Urdu quick-chip added",
      "Mujhe appointment chahiye" in app_js or "mujhe" in app_js.lower())
check("Quick chips now include doctor availability",
      "doctors" in app_js.lower())
check("Receptionist named Zara in HTML header",
      "Zara" in index_html)
check("Input placeholder mentions Roman Urdu",
      "mujhe" in index_html.lower() or "Roman" in index_html or "chahiye" in index_html)


# ---------------------------------------------------------------------------
# 9. Prompt length sanity (not too short, not grotesquely large)
# ---------------------------------------------------------------------------
print("\n=== Prompt Sanity ===")

prompt_len = len(prompt)
check(f"Prompt is substantive (>1000 chars, got {prompt_len})", prompt_len > 1000)
check(f"Prompt is not excessively large (<12000 chars, got {prompt_len})", prompt_len < 12000)
check("Prompt ends with CLINIC INFORMATION block",
      "CLINIC INFORMATION" in prompt)
check("Clinic FAQ content is injected into prompt",
      "Green Valley" in prompt or "Opening Hours" in prompt)


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
print()
passed = sum(1 for _, ok, _ in results if ok)
failed = sum(1 for _, ok, _ in results if not ok)
print("=" * 60)
print(f"Results: {passed} passed, {failed} failed out of {len(results)} tests.")

if failed:
    print("\nFailed:")
    for label, ok, detail in results:
        if not ok:
            print(f"  FAIL: {label}" + (f" — {detail}" if detail else ""))
    sys.exit(1)
else:
    print("All personality & compatibility tests passed!")
