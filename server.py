"""Web server entry point.

Run:
    python server.py
  or:
    uvicorn server:app --reload

Then open http://localhost:8000 in your browser.

Endpoints (defined in app/api/routes.py):
    POST /api/chat    {session_id, message} → {reply}
    POST /api/reset   {session_id}          → {ok}
    GET  /api/health                        → status + calendar mode
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

# Load .env BEFORE importing any app modules so env vars are available.
load_dotenv()

import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.routes import router
from app.core.config import get_host, get_port
from app.core.middleware import register_middleware

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s %(name)s: %(message)s",
)
# Suppress overly chatty third-party loggers.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("openai").setLevel(logging.WARNING)

logger = logging.getLogger("server")

# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Clinic AI Receptionist",
    # Hide the auto-generated docs in production — they expose the API surface.
    # Set SHOW_DOCS=true in .env if you need them during development.
    docs_url="/docs" if os.getenv("SHOW_DOCS", "false").lower() == "true" else None,
    redoc_url=None,
)

# Middleware (CORS, rate-limiting, security headers, request size limit).
register_middleware(app)

# API routes.
app.include_router(router)

# Static frontend — mounted last so it doesn't shadow the /api routes.
_FRONTEND_DIR = Path(__file__).resolve().parent / "frontend"
if _FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=_FRONTEND_DIR, html=True), name="frontend")

logger.info("Clinic AI Receptionist ready.")

# ---------------------------------------------------------------------------
# Direct execution
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    uvicorn.run(
        "server:app",
        host=get_host(),
        port=get_port(),
        reload=False,
    )