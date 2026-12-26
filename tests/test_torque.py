"""Fast checks for the public API boundary and browser origin policy."""
from __future__ import annotations

import sys
import time
from collections import deque
from pathlib import Path

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
import main  # noqa: E402

client = TestClient(main.app)


def test_health_is_ready() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_allowed_http_origin_receives_cors_header() -> None:
    response = client.get("/health", headers={"Origin": "http://127.0.0.1:5500"})
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5500"


def test_disallowed_websocket_origin_is_closed_with_policy_code() -> None:
    try:
        with client.websocket_connect("/ws/voice", headers={"origin": "https://untrusted.example"}):
            raise AssertionError("disallowed websocket was accepted")
    except WebSocketDisconnect as error:
        assert error.code == 1008


def test_allowed_websocket_gets_ready_message() -> None:
    with client.websocket_connect("/ws/voice", headers={"origin": "http://localhost:5500"}) as socket:
        assert socket.receive_json() == {"type": "ready", "transport": "livekit"}


def test_presets_and_operations_are_available() -> None:
    assert client.get("/solutions").json()["presets"]
    data = client.get("/ops").json()
    assert "schedule" in data and "deliveries" in data


def test_chat_has_safe_local_fallback_and_rejects_bad_input() -> None:
    response = client.post("/chat", json={"text": "question with no local match"})
    assert response.status_code == 200
    assert response.json()["mode"] == "offline-fallback"
    assert client.post("/chat", json={"text": " "}).status_code == 400
    assert client.post("/chat", json={"text": "x" * 501}).status_code == 400


def test_diagnostic_validation_returns_400_not_500() -> None:
    response = client.post("/diagnostics/assess", json={"preset_id": "missing"})
    assert response.status_code == 400
    assert response.json()["code"] == 400


def test_static_page_uses_relative_assets_and_one_saved_api_origin() -> None:
    frontend = Path(__file__).resolve().parents[1] / "frontend"
    page = (frontend / "index.html").read_text(encoding="utf-8")
    bootstrap = (frontend / "js" / "bootstrap.js").read_text(encoding="utf-8")
    assert './css/styles.css' in page and './js/app.js' in page
    assert "torque-api-base-url" in bootstrap
    assert "http://127.0.0.1:8000" in bootstrap
    assert "protocol === 'https:' ? 'wss:' : 'ws:'" in bootstrap


def test_sensitive_routes_return_json_429_when_limited() -> None:
    main._requests.clear()
    main._requests["testclient"] = deque([time.monotonic()] * 30)
    response = client.post("/chat", json={"text": "unsupported local question"},
                           headers={"Origin": "http://127.0.0.1:5500"})
    assert response.status_code == 429
    assert response.json()["code"] == 429
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5500"
    main._requests.clear()
