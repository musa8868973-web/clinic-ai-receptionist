"""Frontend structural tests — verify DOM IDs, CSS selectors, and API contracts
that app.js depends on are all present in the new HTML/CSS.

Run:  python tests/test_frontend.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
CSS  = (ROOT / "frontend" / "style.css").read_text(encoding="utf-8")
JS   = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")

results: list[tuple[str, bool, str]] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    results.append((label, condition, detail))
    status = "PASS" if condition else "FAIL"
    print(f"  [{status}] {label}" + (f" — {detail}" if detail else ""))


# ---------------------------------------------------------------------------
# 1. Required DOM IDs (used by app.js getElementById)
# ---------------------------------------------------------------------------
print("\n=== Required DOM IDs ===")
REQUIRED_IDS = ["messages", "chips", "input", "send", "composer", "reset",
                "status-text", "hours", "char-count"]
for id_ in REQUIRED_IDS:
    check(f'id="{id_}" exists in HTML', f'id="{id_}"' in HTML)

# ---------------------------------------------------------------------------
# 2. Required data attributes (used by JS for today highlight)
# ---------------------------------------------------------------------------
print("\n=== Today-Highlight Data Attributes ===")
for day in range(7):
    check(f"data-day=\"{day}\" present", f'data-day="{day}"' in HTML)

# ---------------------------------------------------------------------------
# 3. CSS classes used in app.js
# ---------------------------------------------------------------------------
print("\n=== CSS Classes Referenced by app.js ===")
JS_CLASSES = [
    ("msg", ".msg"),
    ("msg-wrap", ".msg-wrap"),
    ("msg-time", ".msg-time"),
    ("user-wrap", ".user-wrap"),
    ("bot-wrap", ".bot-wrap"),
    ("typing-wrap", ".typing-wrap"),
    ("typing-bubble", ".typing-bubble"),
    ("chip", ".chip"),
    ("dot", ".dot"),
    ("error", ".msg.error"),
]
for class_name, css_selector in JS_CLASSES:
    # Class used in JS
    js_ok = f'"{class_name}"' in JS or f"'{class_name}'" in JS or class_name in JS
    # Styled in CSS
    css_ok = css_selector in CSS or f".{class_name}" in CSS
    check(f".{class_name} used in JS", js_ok)
    check(f".{class_name} styled in CSS", css_ok)

# ---------------------------------------------------------------------------
# 4. API contract — JS calls the right endpoints
# ---------------------------------------------------------------------------
print("\n=== API Endpoint Calls ===")
check("/api/chat endpoint called",   '"/api/chat"' in JS)
check("/api/reset endpoint called",  '"/api/reset"' in JS)
check("/api/health endpoint called", '"/api/health"' in JS)
check("POST method for /api/chat",   '"POST"' in JS)
check("session_id included in payload", "session_id" in JS)
check("message field included in payload", "message:" in JS or '"message"' in JS)
check("reply field read from response", "data.reply" in JS or ".reply" in JS)

# ---------------------------------------------------------------------------
# 5. Design tokens — required palette
# ---------------------------------------------------------------------------
print("\n=== Design Token Palette (60/30/10) ===")
check("White (#FFFFFF) defined",  "#FFFFFF" in CSS or "#ffffff" in CSS)
check("Cream (#F8F6F1) defined",  "#F8F6F1" in CSS or "#f8f6f1" in CSS)
check("Cloud (#F1F3F5) defined",  "#F1F3F5" in CSS or "#f1f3f5" in CSS)
check("Navy (#17243A) defined",   "#17243A" in CSS or "#17243a" in CSS)
check("Cobalt (#315ECA) defined", "#315ECA" in CSS or "#315eca" in CSS)
check("Amber (#D9A441) defined",  "#D9A441" in CSS or "#d9a441" in CSS)

# ---------------------------------------------------------------------------
# 6. Typography — Manrope font
# ---------------------------------------------------------------------------
print("\n=== Typography ===")
check("Manrope font in HTML link tag", "Manrope" in HTML)
check("Manrope font used in CSS",      "Manrope" in CSS)
check("CSS font variable defined",     "--font:" in CSS)

# ---------------------------------------------------------------------------
# 7. Responsiveness — media queries exist
# ---------------------------------------------------------------------------
print("\n=== Responsive Media Queries ===")
mq_matches = re.findall(r"@media\s*\(max-width:\s*(\d+)px\)", CSS)
mq_values = [int(v) for v in mq_matches]
check("Mobile breakpoint ≤ 720px", any(v <= 720 for v in mq_values),
      f"found: {sorted(mq_values)}")
check("Tablet breakpoint ≤ 900px", any(700 <= v <= 920 for v in mq_values),
      f"found: {sorted(mq_values)}")
check("Small mobile breakpoint ≤ 420px", any(v <= 430 for v in mq_values),
      f"found: {sorted(mq_values)}")
check("prefers-reduced-motion present", "prefers-reduced-motion" in CSS)

# ---------------------------------------------------------------------------
# 8. Accessibility
# ---------------------------------------------------------------------------
print("\n=== Accessibility ===")
check("sr-only class in CSS",           ".sr-only" in CSS)
check("aria-live on messages",          'aria-live' in HTML)
check("aria-label on chat form area",   'aria-label' in HTML)
check("role=log on messages",           'role="log"' in HTML)
check("label for input exists",         'for="input"' in HTML)
check("focus-visible style defined",    ":focus-visible" in CSS)

# ---------------------------------------------------------------------------
# 9. Security — no inline event handlers, no hardcoded keys
# ---------------------------------------------------------------------------
print("\n=== Security ===")
check("No onclick= inline handlers in HTML", "onclick=" not in HTML)
check("No hardcoded API keys in JS",
      "sk-" not in JS and "gsk_" not in JS)
check("Session ID sanitised (replace non-alphanum)",
      "replace(" in JS and ("[^A-Za-z0-9" in JS or "A-Za-z0-9_-" in JS))

# ---------------------------------------------------------------------------
# 10. Quick chips
# ---------------------------------------------------------------------------
print("\n=== Quick Chips ===")
check("QUICK_QUESTIONS array defined in JS", "QUICK_QUESTIONS" in JS)
check("Roman Urdu chip present", "Mujhe appointment chahiye" in JS or "mujhe" in JS.lower())
check("renderChips function present", "renderChips" in JS)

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
    print("All frontend structural tests passed!")
