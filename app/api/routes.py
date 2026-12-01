"""FastAPI route handlers.

Each handler delegates to a service layer; there is no business logic here.
Routes are mounted on an APIRouter so server.py can include them cleanly.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from app.api.schemas import (
    ChatRequest,
    ChatResponse,
    HealthResponse,
    ResetRequest,
    ResetResponse,
)
from app.core.config import get_llm_model
from app.services.chat_service import get_or_create_session, reset_session
from src import calendar_agent
from src.bot_engine import BotError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")


@router.get("/health", response_model=HealthResponse, tags=["health"])
def health() -> HealthResponse:
    """Liveness check; also reports calendar mode and configured model."""
    return HealthResponse(
        status="ok",
        calendar_mode="demo" if calendar_agent.is_mock() else "google",
        model=get_llm_model(),
    )


@router.post("/chat", response_model=ChatResponse, tags=["chat"])
def chat(payload: ChatRequest) -> ChatResponse:
    """Accept a user message and return the assistant's reply.

    Runs in a synchronous thread (plain ``def``) so the blocking LLM call
    does not stall the event loop.
    """
    bot = get_or_create_session(payload.session_id)
    try:
        reply = bot.chat(payload.message.strip())
    except BotError as exc:
        # Log the technical detail server-side; never expose it to the client.
        logger.error("Bot error for session %s: %s", payload.session_id, exc)
        raise HTTPException(
            status_code=502,
            detail="The assistant is temporarily unavailable. Please try again.",
        ) from exc
    return ChatResponse(reply=reply)


@router.post("/reset", response_model=ResetResponse, tags=["chat"])
def reset(payload: ResetRequest) -> ResetResponse:
    """Clear conversation history for the given session."""
    reset_session(payload.session_id)
    return ResetResponse(ok=True)
