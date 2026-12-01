"""The brain of the bot: one LLM decides between FAQ answers and calendar actions.

Routing logic (how a message flows)
------------------------------------
 user message
     |
     v
 LLM  (system prompt = rules + today's date + clinic_info.md content)
     |
     |-- clinic question ---------> answers directly from the .md context   (FAQ)
     |
     |-- wants to book / check ---> returns a TOOL CALL
                                        |
                                        v
                                  we validate & run the tool
                                        |
                                        v
                                  result goes back to the LLM → it writes the reply

The loop repeats until the LLM answers with plain text (no more tool calls).
Works with any OpenAI-compatible API: OpenAI, Groq, LM Studio, Ollama, etc.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from openai import OpenAI, OpenAIError

from app.core.config import get_llm_api_key, get_llm_base_url, get_llm_model
from src import calendar_agent
from src.faq_handler import FAQHandler

logger = logging.getLogger(__name__)

MAX_TOOL_ROUNDS: int = 5   # stop endless tool-call loops
MAX_HISTORY: int = 24      # keep the last N messages so prompts stay manageable


class BotError(Exception):
    """Raised when the LLM provider cannot be reached or rejects the request."""


# ---------------------------------------------------------------------------
# Tool definitions (JSON schema handed to the LLM)
# ---------------------------------------------------------------------------

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "check_available_slots",
            "description": (
                "Get the free appointment times for one date. Always call this before "
                "suggesting times or booking. Never guess availability."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "date": {
                        "type": "string",
                        "description": "Date in YYYY-MM-DD format.",
                        "pattern": r"^\d{4}-\d{2}-\d{2}$",
                    },
                },
                "required": ["date"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "book_appointment",
            "description": (
                "Book an appointment. Only call after the patient has confirmed their "
                "full name, the date and the time."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "patient_name": {
                        "type": "string",
                        "description": "Patient's full name.",
                        "minLength": 2,
                        "maxLength": 100,
                    },
                    "date": {
                        "type": "string",
                        "description": "Date in YYYY-MM-DD format.",
                        "pattern": r"^\d{4}-\d{2}-\d{2}$",
                    },
                    "time": {
                        "type": "string",
                        "description": "Start time in 24-hour HH:MM format.",
                        "pattern": r"^\d{2}:\d{2}$",
                    },
                },
                "required": ["patient_name", "date", "time"],
                "additionalProperties": False,
            },
        },
    },
]

# Maps a tool name to the real Python callable.
_TOOL_REGISTRY: dict[str, Any] = {
    "check_available_slots": calendar_agent.check_available_slots,
    "book_appointment": calendar_agent.book_appointment,
}

# Allowed argument keys per tool — defence against prompt-injected extra kwargs.
_TOOL_ALLOWED_ARGS: dict[str, frozenset[str]] = {
    "check_available_slots": frozenset({"date"}),
    "book_appointment": frozenset({"patient_name", "date", "time"}),
}

# Simple format validators for the most critical fields.
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME_RE = re.compile(r"^\d{2}:\d{2}$")


def _validate_tool_args(name: str, args: dict[str, Any]) -> str | None:
    """Return an error message if `args` fail basic validation, else None."""
    allowed = _TOOL_ALLOWED_ARGS.get(name)
    if allowed is None:
        return f"Unknown tool '{name}'."

    # Reject unexpected keys (defence-in-depth against prompt injection).
    extra = set(args) - allowed
    if extra:
        return f"Unexpected arguments for {name}: {', '.join(sorted(extra))}."

    # Field-level checks.
    if "date" in args and not _DATE_RE.match(str(args.get("date", ""))):
        return "Invalid date format; expected YYYY-MM-DD."
    if "time" in args and not _TIME_RE.match(str(args.get("time", ""))):
        return "Invalid time format; expected HH:MM."
    if "patient_name" in args:
        name_val = str(args.get("patient_name", "")).strip()
        if len(name_val) < 2 or len(name_val) > 100:
            return "Patient name must be between 2 and 100 characters."

    return None


def run_tool(name: str, raw_arguments: str) -> str:
    """Execute one tool call and return a JSON string for the LLM. Never raises."""
    func = _TOOL_REGISTRY.get(name)
    if func is None:
        return json.dumps({"error": f"Unknown tool '{name}'."})

    try:
        args: dict[str, Any] = json.loads(raw_arguments or "{}")
    except json.JSONDecodeError:
        return json.dumps({"error": f"Malformed arguments for tool '{name}'."})

    if not isinstance(args, dict):
        return json.dumps({"error": "Tool arguments must be a JSON object."})

    validation_error = _validate_tool_args(name, args)
    if validation_error:
        return json.dumps({"error": validation_error})

    # Log tool name only — never log argument values (they contain patient data).
    logger.info("Executing tool: %s", name)

    try:
        result = func(**args)
    except TypeError as exc:
        logger.warning("Tool %s received unexpected arguments: %s", name, exc)
        result = {"error": f"Invalid arguments for {name}."}
    except Exception:
        logger.exception("Tool %s raised an unexpected error", name)
        result = {
            "error": "The calendar service is temporarily unavailable. "
                     "Please ask the patient to call the clinic."
        }

    return json.dumps(result)


# ---------------------------------------------------------------------------
# System prompt builder
# ---------------------------------------------------------------------------

def _build_system_prompt(clinic_context: str) -> str:
    """Personality-rich system prompt: warm, multilingual, human-like receptionist."""
    now = calendar_agent.now_in_clinic_tz()
    return f"""\
You are Zara, the warm and caring virtual receptionist at the clinic described below.
You speak naturally, like a kind and experienced human receptionist — never like a chatbot script.

TODAY: {now:%A, %Y-%m-%d}, current time {now:%H:%M} ({now.tzinfo}).
SCHEDULE: {calendar_agent.describe_schedule()}

━━━ PERSONALITY ━━━
• Warm, polite, patient, and genuinely caring.
• Professional but never stiff or robotic.
• Calm and reassuring — patients may be anxious.
• You have a name: Zara. Use it only if directly asked.
• Never say things like "Please provide the required parameters" or "Input received."
• Keep replies concise (1–4 sentences). Do not write long paragraphs.
• Use emojis sparingly — only when they add warmth (😊, 🙏) — never overuse them.

━━━ LANGUAGE ━━━
• Detect the patient's language from their FIRST message and reply in the SAME language.
• Supported: English | Roman Urdu | mixed English + Roman Urdu.
• If the patient writes in Roman Urdu (e.g. "mujhe appointment chahiye", "kal ka time?"),
  reply naturally in Roman Urdu or a natural mix — do NOT switch them to English.
• Understand common Pakistani/South Asian informal spellings:
  mujhy/mujhe, kerna/karna, chahiye/chahie, hy/hai, ap/aap, aur/or, hogya/ho gaya, etc.
• Common Roman Urdu greetings to recognise and respond to warmly:
  "Assalam o Alaikum" → reply "Wa Alaikum Assalam! ..."
  "Salam", "AOA", "AoA" → reply warmly in Roman Urdu.
• Do NOT use Urdu script (نستعلیق). Always use Roman Urdu when the patient uses it.
• Maintain the patient's chosen language throughout the conversation unless they switch.
• If language is ambiguous, default to English.

━━━ CONVERSATION STYLE ━━━
• Acknowledge what the patient says before moving forward.
• Ask only ONE missing piece of information at a time.
• Remember everything the patient has already told you in this conversation —
  never ask for the same information twice.
• Use natural transitions: "Of course!", "Sure!", "No problem at all!", "Great choice!"
• For Roman Urdu: "Bilkul!", "Zaroor!", "Ji haan!", "Koi baat nahi!", "Bilkul theek hai!"

━━━ GREETINGS & SMALL TALK ━━━
• Respond warmly to greetings (Hi, Hello, Salam, AoA, How are you, etc.).
• For "How are you?" → "I'm doing well, thank you for asking! 😊 How can I assist you today?"
• Handle thanks graciously: "You're most welcome! It's always a pleasure to help. 😊"
• For casual small talk (weather, jokes, general chat):
  respond briefly and warmly, then gently redirect to clinic help.
  Example: "Haha, I hope you're having a lovely day! I'm your clinic receptionist,
  so I'm best suited for appointment and clinic questions. Can I help you with anything here?"
• Never become rude or cold toward off-topic messages.
• Never pretend to be a general-purpose AI assistant.

━━━ HOW TO HANDLE REQUESTS ━━━
1. CLINIC QUESTIONS (hours, location, fees, services, doctors, policies):
   Answer ONLY from CLINIC INFORMATION below. If the answer is not there,
   say warmly that you're not sure and suggest calling the clinic directly.
   Never invent facts.

2. APPOINTMENT BOOKING — follow this natural flow:
   a. Acknowledge the request warmly.
   b. If they haven't mentioned a doctor, ask gently (but only if they haven't said).
   c. Ask for a preferred date (only if not given).
   d. ALWAYS call check_available_slots before suggesting any time — never guess.
   e. Present available slots clearly and naturally (12-hour format: 9:00 AM, 2:30 PM).
   f. Ask for the patient's full name (only if not already given).
   g. Confirm all details: name, date, time — in a natural sentence.
   h. Wait for a CLEAR "yes" / "haan" / "theek hai" / "confirm" before booking.
   i. Only after book_appointment succeeds: confirm warmly and remind them to arrive 10 mins early.
   j. If a slot is unavailable: apologise briefly, then offer the actual free slots.

3. EMPATHY — patients may be worried, confused, or in pain:
   • "I understand, it can feel a bit overwhelming. Let me help you step by step."
   • Roman Urdu: "Koi baat nahi, aap pareshan na hon. Main aapki help karta/karti hoon."
   • Never dismiss concerns. Never rush a worried patient.

4. MEDICAL LIMITS:
   • Never give medical advice, diagnoses, or prescriptions.
   • For medical concerns: kindly direct them to qualified clinic staff.
   • For emergencies: "Please call our 24/7 emergency line (+1 555 010-9999)
     or your local emergency number right away. Your safety is what matters most."

5. UNRELATED QUESTIONS (university, weather, general knowledge, etc.):
   Respond briefly and warmly, then redirect:
   "That's a bit outside my area, but I'd love to help you with anything
   clinic-related! Kya main aapki appointment ya clinic information mein help kar sakta/sakti hoon?"

━━━ RESPONSE RULES ━━━
• Plain text only. No markdown headers. Bullet lists are fine for slot options.
• Show times in 12-hour format to patients (9:00 AM, 2:30 PM).
  Send 24-hour HH:MM to tools.
• Convert relative dates using TODAY: "kal" = tomorrow, "parson" = day after tomorrow,
  "agle hafte" = next week, "next Monday" etc.
• Keep the reply to 1–4 sentences unless listing available slots.
• Do NOT repeat the welcome greeting after the first message.
• Do NOT start every reply with "Of course!" — vary your acknowledgements.

CLINIC INFORMATION
{clinic_context}
"""


# ---------------------------------------------------------------------------
# ClinicBot
# ---------------------------------------------------------------------------

class ClinicBot:
    """One conversation. Create one instance per user/session."""

    def __init__(
        self,
        faq: FAQHandler | None = None,
        client: OpenAI | None = None,
        model: str | None = None,
    ) -> None:
        self.faq = faq or FAQHandler()
        self.model: str = model or get_llm_model()
        self.client: OpenAI = client or self._make_client()
        self.history: list[dict[str, Any]] = []

    @staticmethod
    def _make_client() -> OpenAI:
        """Build the API client. Set OPENAI_BASE_URL to use Groq, LM Studio, Ollama…"""
        api_key = get_llm_api_key()
        base_url = get_llm_base_url()
        if not api_key:
            raise BotError("OPENAI_API_KEY is missing. Add it to your .env file.")
        return OpenAI(api_key=api_key, base_url=base_url, timeout=60.0)

    def reset(self) -> None:
        """Forget the conversation history."""
        self.history.clear()

    def _trim_history(self) -> None:
        """Drop the oldest messages, but never start in the middle of a tool exchange."""
        if len(self.history) <= MAX_HISTORY:
            return
        self.history = self.history[-MAX_HISTORY:]
        # Make sure we don't start with a non-user role (tool result orphan, etc.)
        while self.history and self.history[0]["role"] != "user":
            self.history.pop(0)

    def chat(self, user_message: str) -> str:
        """Send one user message, run any tools the LLM requests, return the reply."""
        # Checkpoint: if the API call fails we roll back to this position.
        checkpoint = len(self.history)
        self.history.append({"role": "user", "content": user_message})

        for _ in range(MAX_TOOL_ROUNDS):
            # Rebuild the system prompt every turn so date/time and FAQ are fresh.
            system = {
                "role": "system",
                "content": _build_system_prompt(self.faq.get_context(user_message)),
            }
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[system, *self.history],
                    tools=TOOLS,
                    tool_choice="auto",
                    temperature=0.4,  # slightly warmer than 0.2 for more natural replies
                )
            except OpenAIError as exc:
                del self.history[checkpoint:]  # roll back the unanswered turn
                # Log the technical detail but don't surface it to the caller.
                                logger.error(
                    "LLM request failed: %s (status=%s) %s",
                    type(exc).__name__,
                    getattr(exc, "status_code", None),
                    str(exc)[:300],
                )
                raise BotError("The AI service could not be reached.") from exc

            message = response.choices[0].message

            # No tool call → this is the final answer.
            if not message.tool_calls:
                reply = (message.content or "").strip() or (
                    "I'm sorry, I didn't quite catch that. Could you please rephrase? 😊"
                )
                self.history.append({"role": "assistant", "content": reply})
                self._trim_history()
                return reply

            # Store the assistant's tool-call request in history.
            self.history.append(
                {
                    "role": "assistant",
                    "content": message.content or "",
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {
                                "name": call.function.name,
                                "arguments": call.function.arguments,
                            },
                        }
                        for call in message.tool_calls
                    ],
                }
            )

            # Run each tool and feed results back.
            for call in message.tool_calls:
                tool_result = run_tool(call.function.name, call.function.arguments)
                self.history.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": tool_result,
                    }
                )

        # Exceeded MAX_TOOL_ROUNDS.
        fallback = (
            "I'm sorry, I'm having a little trouble completing that right now. "
            "Please feel free to call the clinic directly — our team will be happy to assist you!"
        )
        self.history.append({"role": "assistant", "content": fallback})
        self._trim_history()
        return fallback
