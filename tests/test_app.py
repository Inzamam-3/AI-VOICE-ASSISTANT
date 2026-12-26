"""Fast checks for startup, conversational turns, static files, and WS origins."""
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.main import app

client = TestClient(app)


def test_health_and_single_server_frontend() -> None:
    assert client.get("/health").json()["status"] == "ok"
    page = client.get("/")
    assert page.status_code == 200
    assert './css/styles.css' in page.text and './js/app.js' in page.text


def test_session_greeting_and_two_turn_diagnostic_fallback(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    started = client.post("/session/start")
    assert started.status_code == 200
    assert "What is the make and model" in started.json()["message"]
    session_id = started.json()["session_id"]

    first = client.post("/chat", json={"session_id": session_id, "text": "Honda City, my car won’t start"}).json()
    assert "dashboard lights" in first["message"]
    second = client.post("/chat", json={"session_id": session_id, "text": "The lights are dim and I hear a click"}).json()
    assert "engine turn over" in second["message"]
    final = client.post("/chat", json={"session_id": session_id, "text": "It stays silent"}).json()
    assert final["stage"] == "follow_up"
    assert final["solution"]["car_model"] == "Honda City"
    assert final["solution"]["safety"]
    assert final["solution"]["checklist"]


def test_schedule_and_input_errors() -> None:
    assert client.get("/ops").json()["schedule"]
    assert client.post("/chat", json={"session_id": "x", "text": " "}).status_code == 400
    assert client.post("/chat", json={"session_id": "x", "text": "x" * 501}).status_code == 400


def test_http_cors_and_websocket_origin_policy() -> None:
    response = client.get("/health", headers={"Origin": "http://127.0.0.1:5500"})
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5500"
    with client.websocket_connect("/ws/voice", headers={"origin": "http://localhost:5500"}) as socket:
        assert socket.receive_json()["type"] == "ready"
    try:
        with client.websocket_connect("/ws/voice", headers={"origin": "https://untrusted.example"}):
            raise AssertionError("disallowed origin connected")
    except WebSocketDisconnect as error:
        assert error.code == 1008


def test_websocket_accepts_a_text_turn() -> None:
    session_id = client.post("/session/start").json()["session_id"]
    with client.websocket_connect("/ws/voice", headers={"origin": "http://127.0.0.1:5500"}) as socket:
        assert socket.receive_json()["type"] == "ready"
        socket.send_json({"session_id": session_id, "text": "I drive a Honda City"})
        reply = socket.receive_json()
        assert reply["type"] == "reply"
        assert "problem" in reply["message"]
