"""Command-line chat with the Clinic AI Receptionist.

Run:
    python main.py

Commands inside the chat:
    /reset   start a new conversation
    /quit    exit
"""

from __future__ import annotations

import logging
import sys

from dotenv import load_dotenv

# Load .env BEFORE importing any app/src modules so env vars are available.
load_dotenv()

from src import calendar_agent  # noqa: E402
from src.bot_engine import BotError, ClinicBot  # noqa: E402

_CYAN = "\033[36m"
_GREEN = "\033[32m"
_DIM = "\033[2m"
_RESET = "\033[0m"


def main() -> int:
    logging.basicConfig(
        level=logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )

    try:
        bot = ClinicBot()
    except (BotError, FileNotFoundError) as exc:
        print(f"Setup problem: {exc}")
        return 1

    mode = "DEMO calendar (local file)" if calendar_agent.is_mock() else "Google Calendar"
    print(f"\n{_GREEN}Green Valley Family Clinic — AI Receptionist{_RESET}")
    print(f"{_DIM}Model: {bot.model}  |  Calendar: {mode}")
    print(f"Type /reset to start over, /quit to exit.{_RESET}\n")
    print(
        f"{_CYAN}Bot:{_RESET} Hello! I can answer questions about the clinic "
        "or book an appointment. How can I help?\n"
    )

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            return 0

        if not user_input:
            continue
        if user_input.lower() in {"/quit", "/exit", "quit", "exit"}:
            print("Goodbye!")
            return 0
        if user_input.lower() == "/reset":
            bot.reset()
            print(f"{_DIM}Conversation cleared.{_RESET}\n")
            continue

        try:
            reply = bot.chat(user_input)
        except BotError as exc:
            print(f"{_DIM}[error] {exc}{_RESET}\n")
            continue

        print(f"\n{_CYAN}Bot:{_RESET} {reply}\n")


if __name__ == "__main__":
    sys.exit(main())
