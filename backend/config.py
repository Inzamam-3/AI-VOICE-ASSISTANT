"""Environment loading and explicit browser origin policy."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(Path(__file__).resolve().parent / ".env", override=False)

LOCAL_ORIGINS = (
    "http://127.0.0.1:5500",
    "http://localhost:5500",
    "http://127.0.0.1:8000",
    "http://localhost:8000",
)


def allowed_origins() -> tuple[str, ...]:
    configured = [part.strip().rstrip("/") for part in os.getenv("ALLOWED_ORIGINS", "").split(",") if part.strip()]
    return tuple(dict.fromkeys((*LOCAL_ORIGINS, *configured)))


def api_host() -> str:
    return os.getenv("API_HOST", "127.0.0.1")


def api_port() -> int:
    return int(os.getenv("API_PORT", "8000"))
