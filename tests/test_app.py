"""Regression tests for the vehicle conversation state machine and API surface."""
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def use_local_fallback(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)


def start() -> tuple[str, str]:
    response = client.post("/session/start")
    assert response.status_code == 200
    data = response.json()
    return data["session_id"], data["message"]


def say(session_id: str, text: str) -> dict:
    response = client.post("/chat", json={"session_id": session_id, "text": text})
    assert response.status_code == 200
    return response.json()


def test_exact_brake_loop_regression_and_grounded_solution(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    session_id, greeting = start()
    assert "make and model" in greeting

    vehicle = say(session_id, "Honda City")
    assert vehicle["stage"] == "ask_issue"
    issue = say(session_id, "My brakes feel soft.")
    assert "What problem or symptom" not in issue["message"]
    assert issue["issue_category"] == "brakes"
    assert issue["stage"] == "followup_1"

    first = say(session_id, "The pedal sinks almost to the floor")
    assert first["stage"] == "followup_2"
    final = say(session_id, "Yes the brake light is on")
    assert final["stage"] == "diagnosis_complete"
    assert "do not drive" in final["message"].casefold()
    solution = final["custom_solution"]
    assert solution["car_model"] == "Honda City"
    assert solution["issue"] == "My brakes feel soft."
    assert solution["checklist"]


def test_stt_homophone_break_advances_to_brake_followup() -> None:
    session_id, _ = start()
    assert say(session_id, "Honda City")["stage"] == "ask_issue"
    result = say(session_id, "I am saying about break")
    assert result["issue_category"] == "brakes"
    assert result["stage"] == "followup_1"


def test_single_word_brake_advances_without_repeating_prompt() -> None:
    session_id, _ = start()
    say(session_id, "Honda City")
    result = say(session_id, "brake")
    assert result["issue_category"] == "brakes"
    assert result["stage"] == "followup_1"
    assert "What problem or symptom" not in result["message"]


def test_combined_vehicle_and_no_start_turn_and_explicit_static_mounts() -> None:
    page = client.get("/")
    assert page.status_code == 200 and "Torque Studio" in page.text
    assert client.get("/css/styles.css").status_code == 200
    assert client.get("/js/app.js").status_code == 200
    assert client.get("/health").json()["status"] == "ok"

    session_id, _ = start()
    result = say(session_id, "Hyundai Creta, my car won't start")
    assert result["car_model"] == "Hyundai Creta"
    assert result["issue_category"] == "no_start"
    assert result["stage"] == "followup_1"


def test_unknown_power_window_issue_finishes_after_two_followups() -> None:
    session_id, _ = start()
    assert say(session_id, "Maruti Swift")["stage"] == "ask_issue"
    issue = say(session_id, "My power window is stuck")
    assert issue["issue_category"] == "general"
    assert issue["stage"] == "followup_1"
    assert say(session_id, "It happens on the driver door")["stage"] == "followup_2"
    final = say(session_id, "No warning light");
    assert final["stage"] == "diagnosis_complete"
    assert final["custom_solution"]["checklist"]


def test_no_consecutive_replies_repeat_and_websocket_origin_is_checked() -> None:
    session_id, previous = start()
    turns = ["Honda City", "brakes", "pedal sinks", "brake warning light is on", "how much might it cost"]
    for turn in turns:
        response = say(session_id, turn)
        assert response["message"].strip().casefold() != previous.strip().casefold()
        previous = response["message"]
    restarted = say(session_id, "start over")
    assert restarted["stage"] == "ask_vehicle_and_issue"
    assert restarted["car_model"] is None
    assert restarted["message"] != previous

    allowed = client.get("/health", headers={"Origin": "http://localhost:8000"})
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:8000"
    with client.websocket_connect("/ws/voice", headers={"origin": "http://127.0.0.1:5500"}) as socket:
        assert socket.receive_json()["type"] == "ready"
    try:
        with client.websocket_connect("/ws/voice", headers={"origin": "https://untrusted.example"}):
            raise AssertionError("disallowed origin connected")
    except WebSocketDisconnect as error:
        assert error.code == 1008


def test_schedule_lookup_and_invalid_input_are_clean() -> None:
    session_id, _ = start()
    assert say(session_id, "Honda City")["stage"] == "ask_issue"
    before = client.get("/health").status_code
    response = say(session_id, "What slots are open tomorrow?")
    assert before == 200
    assert response["operations"]["schedule"]
    assert "09:00 AM" in response["message"]
    assert response["stage"] == "ask_issue"
    assert response["car_model"] == "Honda City"
    assert say(session_id, "brakes")["stage"] == "followup_1"
    assert client.get("/ops").json()["deliveries"]
    assert client.get("/solutions").json()["presets"]
    assert client.post("/chat", json={"session_id": session_id, "text": " "}).status_code == 400
    assert client.post("/chat", json={"session_id": session_id, "text": "x" * 501}).status_code == 400
