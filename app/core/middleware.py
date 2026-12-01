"""Application middleware: CORS, per-IP rate-limiting, security headers.

Imported once by server.py and applied to the FastAPI app instance.
"""

from __future__ import annotations

import time
from collections import defaultdict
from threading import Lock
from typing import Callable

from fastapi import Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import (
    MAX_MESSAGE_BYTES,
    RATE_LIMIT_REQUESTS,
    RATE_LIMIT_WINDOW_SECONDS,
)


# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------

def add_cors(app) -> None:  # type: ignore[no-untyped-def]
    """Allow only same-origin requests in production.

    The frontend is served by the same FastAPI process, so no cross-origin
    access is needed.  Adjust ``allow_origins`` if you deploy the frontend
    separately (e.g. on a CDN).
    """
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:8000", "http://127.0.0.1:8000"],
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )


# ---------------------------------------------------------------------------
# Rate limiting (in-process, per client IP)
# ---------------------------------------------------------------------------

class _RateLimiter:
    """Sliding-window counter per IP address, thread-safe."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self._max = max_requests
        self._window = window_seconds
        self._store: dict[str, list[float]] = defaultdict(list)
        self._lock = Lock()

    def is_allowed(self, client_ip: str) -> bool:
        now = time.monotonic()
        cutoff = now - self._window
        with self._lock:
            timestamps = self._store[client_ip]
            # Drop timestamps outside the current window.
            self._store[client_ip] = [t for t in timestamps if t > cutoff]
            if len(self._store[client_ip]) >= self._max:
                return False
            self._store[client_ip].append(now)
            return True


_limiter = _RateLimiter(RATE_LIMIT_REQUESTS, RATE_LIMIT_WINDOW_SECONDS)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Reject API requests that exceed the per-IP rate limit."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Only rate-limit API calls; static files are exempt.
        if request.url.path.startswith("/api/"):
            client_ip = request.client.host if request.client else "unknown"
            if not _limiter.is_allowed(client_ip):
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too many requests. Please wait a moment and try again."},
                )

        return await call_next(request)


# ---------------------------------------------------------------------------
# Request size guard
# ---------------------------------------------------------------------------

class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    """Reject request bodies larger than MAX_MESSAGE_BYTES."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        if request.method == "POST":
            content_length = request.headers.get("content-length")
            if content_length and int(content_length) > MAX_MESSAGE_BYTES:
                return JSONResponse(
                    status_code=413,
                    content={"detail": "Request body too large."},
                )
        return await call_next(request)


# ---------------------------------------------------------------------------
# Security headers
# ---------------------------------------------------------------------------

class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add conservative security headers to every response."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' https://fonts.googleapis.com; "
            "font-src https://fonts.gstatic.com; "
            "img-src 'self' data:; "
            "connect-src 'self';"
        )
        return response


# ---------------------------------------------------------------------------
# Public helper: register all middleware on the app
# ---------------------------------------------------------------------------

def register_middleware(app) -> None:  # type: ignore[no-untyped-def]
    """Attach all middleware to the FastAPI application.

    Order matters: Starlette applies middleware bottom-up (last added = outermost).
    We want: SecurityHeaders → RateLimit → RequestSizeLimit → CORS → route handler.
    """
    add_cors(app)
    app.add_middleware(RequestSizeLimitMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
