"""Configuration and response handling for the optional model provider."""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx

CONFIG_PATH = Path(__file__).resolve().parent / ".runtime" / "connection.json"


@dataclass(frozen=True)
class ProviderConfig:
    base_url: str
    model: str
    api_key: str = ""

    def public(self) -> dict:
        return {"base_url": self.base_url, "model": self.model, "key_configured": bool(self.api_key)}


class ConnectionErrorInfo(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def load_config() -> ProviderConfig:
    default = ProviderConfig(
        os.getenv("VOICE_API_BASE_URL", os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1")),
        os.getenv("VOICE_API_MODEL", os.getenv("OLLAMA_MODEL", "qwen2.5:3b")),
        os.getenv("VOICE_API_KEY", ""),
    )
    if not CONFIG_PATH.exists():
        return default
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return ProviderConfig(data["base_url"], data["model"], data.get("api_key", ""))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ConnectionErrorInfo(503, "The saved connection settings could not be read.") from exc


def candidate(data: object, current: ProviderConfig) -> ProviderConfig:
    if not isinstance(data, dict):
        raise ConnectionErrorInfo(400, "Please provide valid connection settings.")
    url = data.get("base_url", current.base_url)
    model = data.get("model", current.model)
    key = data.get("api_key", "")
    if not all(isinstance(v, str) for v in (url, model, key)):
        raise ConnectionErrorInfo(400, "The endpoint, model, and key must be text.")
    url = url.strip().rstrip("/")
    try:
        parsed = urlsplit(url)
        valid = parsed.scheme in ("http", "https") and bool(parsed.hostname) and not (
            parsed.username or parsed.password or parsed.query or parsed.fragment)
        _ = parsed.port
    except ValueError:
        valid = False
    if not valid or not model.strip() or len(model) > 200:
        raise ConnectionErrorInfo(400, "Enter a valid HTTP endpoint and model name.")
    path = parsed.path.removesuffix("/chat/completions").rstrip("/") or "/v1"
    url = urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))
    retained_key = current.api_key if url.rstrip("/") == current.base_url.rstrip("/") else ""
    return ProviderConfig(url, model.strip(), "" if data.get("clear_key") is True else key.strip() or retained_key)


def headers(config: ProviderConfig) -> dict[str, str]:
    return {"Authorization": f"Bearer {config.api_key}"} if config.api_key else {}


def test_provider(config: ProviderConfig, transport: httpx.BaseTransport | None = None) -> None:
    """Use the same chat endpoint and model as the worker."""
    try:
        with httpx.Client(timeout=httpx.Timeout(30, connect=4), transport=transport) as client:
            response = client.post(f"{config.base_url.rstrip('/')}/chat/completions",
                headers=headers(config), json={"model": config.model, "stream": False,
                "messages": [{"role": "user", "content": "Reply with OK."}]})
    except (httpx.RequestError, httpx.InvalidURL) as exc:
        raise ConnectionErrorInfo(504 if isinstance(exc, httpx.TimeoutException) else 502,
                                  "The provider could not be reached. Check the endpoint and try again.") from exc
    if response.status_code != 200:
        messages = {400: "The provider did not accept the model or request settings.",
                    401: "The provider did not accept the API key.",
                    403: "The provider does not allow this connection.",
                    429: "The provider is busy or its request limit was reached."}
        status = response.status_code if response.status_code in messages else 502
        raise ConnectionErrorInfo(status, messages.get(status, "The provider could not complete the request. Try again."))
    try:
        choices = response.json()["choices"]
        if not isinstance(choices, list) or not choices or "message" not in choices[0]:
            raise ValueError("Missing chat result")
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise ConnectionErrorInfo(502, "The endpoint did not return a compatible chat response.") from exc


def save_config(config: ProviderConfig) -> None:
    try:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=CONFIG_PATH.parent, delete=False) as f:
            json.dump({"base_url": config.base_url, "model": config.model, "api_key": config.api_key}, f)
            temporary = Path(f.name)
        temporary.replace(CONFIG_PATH)
    except OSError as exc:
        raise ConnectionErrorInfo(503, "The connection settings could not be saved.") from exc
