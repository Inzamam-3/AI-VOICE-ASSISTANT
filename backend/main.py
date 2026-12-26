"""FastAPI routes and static frontend for Torque Studio."""
from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

try:
    from .config import allowed_origins
    from .tools_data import operations, solution_presets
    from .voice_agent import ConversationStore
except ImportError:  # Supports `uvicorn main:app --app-dir backend` in VS Code.
    from config import allowed_origins
    from tools_data import operations, solution_presets
    from voice_agent import ConversationStore

logger = logging.getLogger("torque.api")
ORIGINS = allowed_origins()
FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
app = FastAPI(title="Torque Studio", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=list(ORIGINS), allow_credentials=False,
                   allow_methods=["GET", "POST", "OPTIONS"], allow_headers=["Content-Type"])
conversations = ConversationStore()
recent: dict[str, deque[float]] = defaultdict(deque)


class ChatInput(BaseModel):
    session_id: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=500)


@app.middleware("http")
async def rate_limit_chat(request: Request, call_next):
    if request.url.path in {"/chat", "/session/start"}:
        peer = request.client.host if request.client else "unknown"
        now = time.monotonic()
        window = recent[peer]
        while window and now - window[0] >= 60:
            window.popleft()
        if len(window) >= 45:
            origin = request.headers.get("origin", "").rstrip("/")
            headers = {"Access-Control-Allow-Origin": origin, "Vary": "Origin"} if origin in ORIGINS else {}
            return JSONResponse(status_code=429, headers=headers,
                                content={"message": "Let’s take a short pause, then try again."})
        window.append(now)
    return await call_next(request)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "Torque Studio"}


@app.post("/session/start")
async def start_session() -> dict:
    return conversations.start()


@app.post("/chat")
async def chat(payload: ChatInput) -> dict:
    text = payload.text.strip()
    if not text:
        return JSONResponse(status_code=400, content={"message": "Tell me a little more about the car."})
    if any(term in text.casefold() for term in ("slot", "schedule", "appointment")):
        records = operations()
        openings = "; ".join(f"{item['day']}: {', '.join(item['slots'])}" for item in records["schedule"])
        return {"session_id": payload.session_id,
                "message": f"Here are the sample openings: {openings}. Would you like help with anything else?",
                "stage": "follow_up", "operations": records}
    return await conversations.reply(payload.session_id, text)


@app.get("/solutions")
async def solutions() -> dict:
    return {"presets": solution_presets()}


@app.get("/ops")
async def ops() -> dict:
    return operations()


@app.websocket("/ws/voice")
async def voice_socket(websocket: WebSocket) -> None:
    """Validate browser origin before accepting conversational text messages."""
    origin = websocket.headers.get("origin", "").rstrip("/")
    if origin not in ORIGINS:
        await websocket.close(code=1008, reason="Origin is not allowed")
        return
    await websocket.accept()
    await websocket.send_json({"type": "ready", "message": "Torque Studio is ready."})
    try:
        while True:
            payload = await websocket.receive_json()
            if not isinstance(payload, dict):
                await websocket.send_json({"type": "error", "message": "Please send a short message."})
                continue
            text, session_id = payload.get("text"), payload.get("session_id")
            if not isinstance(text, str) or not isinstance(session_id, str) or not 1 <= len(text) <= 500:
                await websocket.send_json({"type": "error", "message": "Please send a short message."})
                continue
            response = await conversations.reply(session_id, text)
            await websocket.send_json({"type": "reply", **response})
    except Exception as error:
        logger.info("Conversation socket closed (%s)", type(error).__name__)


@app.exception_handler(RequestValidationError)
async def invalid_input(_request: Request, _error: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"message": "Please send a short, valid message."})


@app.exception_handler(Exception)
async def safe_error(_request: Request, error: Exception) -> JSONResponse:
    logger.error("Request failed (%s)", type(error).__name__)
    return JSONResponse(status_code=502, content={"message": "I couldn’t finish that just now. Please try again."})


app.mount("/", StaticFiles(directory=str(FRONTEND), html=True), name="frontend")
