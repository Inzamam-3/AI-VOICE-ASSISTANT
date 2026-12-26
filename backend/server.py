"""Local HTTP entry point for room tokens and current operational data."""
from __future__ import annotations

import os
import uuid
import asyncio
from datetime import datetime, timedelta

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_cors import CORS
from livekit import api
import aiohttp

from db_driver import DatabaseDriver
from connection import ConnectionErrorInfo, candidate, load_config, save_config, test_provider
from runtime_config import AGENT_NAME
from diagnostics import SOLUTIONS, get_solution, match_solution

load_dotenv()
app = Flask(__name__)
_http_origins = [
    "http://127.0.0.1:5500", "http://localhost:5500", "http://127.0.0.1:8000",
    *[s.strip().rstrip("/") for s in os.getenv("ALLOWED_ORIGINS", "").split(",") if s.strip()],
]
CORS(app, origins=list(dict.fromkeys(_http_origins)), supports_credentials=False)
db = DatabaseDriver()


@app.get("/health")
def health():
    return jsonify(status="ok", transport="livekit", data="local SQLite")


@app.get("/diagnostics/presets")
def diagnostic_presets():
    return jsonify(presets=[s.public() for s in SOLUTIONS])


@app.post("/diagnostics/assess")
def diagnostic_assess():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ConnectionErrorInfo(400, "Please provide symptoms or select a preset.")
    preset, symptoms = body.get("preset_id", ""), body.get("symptoms", "")
    if not isinstance(preset, str) or not isinstance(symptoms, str) or len(symptoms) > 1000:
        raise ConnectionErrorInfo(400, "Please enter a short symptom description.")
    solution = get_solution(preset) if preset else match_solution(symptoms)
    if preset and not solution:
        raise ConnectionErrorInfo(400, "That preset is unavailable.")
    return jsonify(solution=solution.public() if solution else None,
                   message="" if solution else "Describe what happens, when it happens, and any warning lights. Include the make, model, year and fuel type.")


@app.get("/context")
def context():
    now = datetime.now().astimezone()
    days = [now.date().isoformat(), (now + timedelta(days=1)).date().isoformat()]
    return jsonify(
        data_mode=db.mode,
        schedule=[{"date": day, "slots": [
            slot for slot in db.get_open_slots(day)
            if day != days[0] or datetime.strptime(slot, "%I:%M %p").time() > now.time().replace(tzinfo=None)
        ]} for day in days],
        deliveries=[{"order_id": d.order_id, "part_name": d.part_name, "status": d.status,
                     "eta_iso": d.eta_iso, "updated_at": d.tracking_updated_at}
                    for d in db.list_deliveries()],
    )


@app.errorhandler(ConnectionErrorInfo)
def connection_error(error: ConnectionErrorInfo):
    return jsonify(ok=False, code=error.status, message=error.message), error.status


@app.errorhandler(500)
def internal_error(_error):
    return jsonify(ok=False, code=502, message="The backend could not complete the request. Please try again."), 502


@app.get("/connection")
def connection_settings():
    return jsonify(ok=True, **load_config().public())


def connection_input():
    body = request.get_json(silent=True)
    if body is None:
        raise ConnectionErrorInfo(400, "Please provide valid connection settings.")
    return candidate(body, load_config())


@app.post("/connection/test")
def connection_test():
    config = connection_input()
    test_provider(config)
    return jsonify(ok=True, message="Connection is working.")


@app.put("/connection")
def connection_save():
    config = connection_input()
    test_provider(config)
    save_config(config)
    return jsonify(ok=True, message="Connection settings saved.", **config.public())


@app.get("/getToken")
def get_token():
    key, secret = os.getenv("LIVEKIT_API_KEY"), os.getenv("LIVEKIT_API_SECRET")
    url = os.getenv("LIVEKIT_URL", "ws://127.0.0.1:7880")
    if not key or not secret:
        return jsonify(ok=False, code=503, message="Voice session settings are incomplete."), 503
    name = (request.args.get("name") or "Guest").strip()[:64] or "Guest"
    room = f"studio-{uuid.uuid4().hex}"
    try:
        token = (api.AccessToken(key, secret).with_identity(f"guest-{uuid.uuid4().hex}")
                 .with_name(name).with_grants(api.VideoGrants(room_join=True, room=room))
                 .with_room_config(api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name=AGENT_NAME)]))
                 .to_jwt())
    except (ValueError, TypeError):
        return jsonify(ok=False, code=503, message="Voice session settings could not be used."), 503
    return jsonify(token=token, url=url, room=room)


async def check_voice_service() -> None:
    async with api.LiveKitAPI(timeout=aiohttp.ClientTimeout(total=4)) as client:
        await client.room.list_rooms(api.ListRoomsRequest(names=["connection-check"]))


def voice_status_error(status: int) -> ConnectionErrorInfo:
    messages = {400: "Voice session settings were not accepted.", 401: "Voice service credentials were not accepted.",
                403: "The voice service does not allow this connection.", 429: "The voice service is busy. Try again shortly."}
    code = status if status in messages else 502
    return ConnectionErrorInfo(code, messages.get(code, "The voice service is unavailable. Try again."))


@app.post("/session/check")
def session_check():
    try:
        asyncio.run(check_voice_service())
    except api.TwirpError as exc:
        raise voice_status_error(exc.status) from exc
    except aiohttp.ClientResponseError as exc:
        # Some service failures are plain text. The SDK's JSON reader can
        # raise ContentTypeError before it constructs a TwirpError.
        raise voice_status_error(exc.status) from exc
    except (ValueError, aiohttp.ClientError, asyncio.TimeoutError, OSError):
        raise ConnectionErrorInfo(503, "The voice service is unavailable. Check that it is running.")
    return jsonify(ok=True, message="Voice service is ready.")


if __name__ == "__main__":
    # Provider checks can take seconds. Handle them independently of room creation.
    app.run(host=os.getenv("FLASK_HOST", "127.0.0.1"), port=int(os.getenv("FLASK_PORT", os.getenv("API_PORT", "8000"))),
            threaded=True, use_reloader=False)
