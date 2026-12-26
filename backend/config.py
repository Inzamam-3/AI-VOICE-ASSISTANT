"""Small, explicit runtime settings shared by the HTTP and WebSocket app."""
from __future__ import annotations

import os
from dotenv import load_dotenv

load_dotenv()

DEFAULT_ORIGINS = (
    "http://127.0.0.1:5500",
    "http://localhost:5500",
    "http://127.0.0.1:8000",
)


def allowed_origins() -> tuple[str, ...]:
    """Return exact allowed browser origins; never enable wildcard CORS."""
    configured = (item.strip().rstrip("/") for item in os.getenv("ALLOWED_ORIGINS", "").split(","))
    return tuple(dict.fromkeys((*DEFAULT_ORIGINS, *(item for item in configured if item))))
