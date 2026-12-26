"""FastAPI entry point for Torque Studio.

Existing JSON handlers remain in server.py and are mounted as WSGI while the
voice worker and browser transport continue using the established LiveKit flow.
"""
from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from typing import Any

from fastapi import FastAPI, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from fastapi.responses import JSONResponse
from a2wsgi import WSGIMiddleware

from config import allowed_origins
from server import app as flask_app
from tools_data import assess, operations, solution_list

logger = logging.getLogger("torque.api")
origins = allowed_origins()


class ChatRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)


app = FastAPI(title="Torque Studio API", version="1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)
_requests: dict[str, deque[float]] = defaultdict(deque)
_limited_paths = {"/chat", "/session", "/getToken", "/connection/test"}


@app.middleware("http")
async def rate_limit_sensitive_routes(request, call_next):
    """Bound public token and provider checks without trusting forwarded IP headers."""
    if request.url.path in _limited_paths:
        peer = request.client.host if request.client else "unknown"
        now = time.monotonic()
        recent = _requests[peer]
        while recent and now - recent[0] >= 60:
            recent.popleft()
        if len(recent) >= 30:
            headers = {}
            origin = request.headers.get("origin", "").rstrip("/")
            if origin in origins:
                headers["Access-Control-Allow-Origin"] = origin
                headers["Vary"] = "Origin"
            return JSONResponse(status_code=429, headers=headers, content={"ok": False, "code": 429,
                                "message": "Too many requests. Wait a minute and try again."})
        recent.append(now)
        if len(_requests) > 1024:
            for address in tuple(_requests):
                if not _requests[address] or now - _requests[address][-1] >= 60:
                    del _requests[address]
    return await call_next(request)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "transport": "livekit", "service": "torque-studio"}


@app.get("/solutions")
async def solutions() -> dict[str, list[dict]]:
    return {"presets": solution_list()}


@app.get("/ops")
async def ops() -> dict:
    return operations()


@app.get("/session")
async def session() -> JSONResponse:
    response = flask_app.test_client().get("/getToken")
    return JSONResponse(content=response.get_json(), status_code=response.status_code)


@app.post("/chat")
async def chat(payload: ChatRequest) -> dict:
    text = payload.text.strip()
    if not text:
        return JSONResponse(status_code=400, content={"ok": False, "message": "Enter a short question or symptom."})
    normalized = text.casefold()
    if any(word in normalized for word in ("slot", "schedule", "appointment", "tomorrow")):
        data = operations()
        lines = [f"{day['date']}: {', '.join(day['slots']) or 'no open slots'}" for day in data["schedule"]]
        return {"message": "Workshop availability: " + "; ".join(lines), "mode": "local-data"}
    result = assess(text)
    if result["solution"]:
        solution = result["solution"]
        return {"message": solution.get("summary", solution.get("title", "Review the suggested checks.")),
                "solution": solution, "mode": "guided-check"}
    return {"message": "The voice service is offline. Try a symptom such as a clicking starter or soft brakes, or ask about tomorrow's schedule.",
            "mode": "offline-fallback"}


@app.websocket("/ws/voice")
async def voice_socket(websocket: WebSocket) -> None:
    """Check WebSocket origins explicitly; CORS middleware does not cover WS."""
    origin = websocket.headers.get("origin", "").rstrip("/")
    if origin not in origins:
        await websocket.close(code=1008, reason="Origin is not allowed")
        return
    await websocket.accept()
    await websocket.send_json({"type": "ready", "transport": "livekit"})
    await websocket.close(code=1000)


@app.exception_handler(Exception)
async def unexpected_error(_request: Any, exc: Exception) -> JSONResponse:
    # Keep internal details and credentials out of client responses and logs.
    logger.error("Unhandled API error (%s)", type(exc).__name__)
    return JSONResponse(
        status_code=502,
        content={"ok": False, "code": 502, "message": "The backend could not complete that request. Check service readiness and try again."},
    )


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Any, _exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"ok": False, "code": 400, "message": "Enter a short, valid request."})


# FastAPI owns the public listener; the existing route set remains available.
app.mount("/", WSGIMiddleware(flask_app))
