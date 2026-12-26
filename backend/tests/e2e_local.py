"""Opt-in local media smoke test using the bundled server and voice models."""
from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from unittest.mock import patch

import numpy as np
from livekit import api, rtc
from piper_tts import PiperVoice

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
from runtime_config import AGENT_NAME


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def generate_audio(path: Path, diagnostic: bool = False) -> None:
    voice = PiperVoice.load(str(ROOT / "models/piper/en_US-lessac-medium.onnx"))
    chunks = list(voice.synthesize("My car won’t start." if diagnostic else "What slots are open tomorrow?"))
    rate = chunks[0].sample_rate
    pcm = np.concatenate([np.frombuffer(c.audio_int16_bytes, dtype=np.int16) for c in chunks])
    audio = np.interp(np.arange(int(len(pcm) * 16000 / rate)) * rate / 16000,
                      np.arange(len(pcm)), pcm).astype(np.int16)
    np.concatenate([audio, np.zeros(16000, dtype=np.int16)]).tofile(path)


async def run_room(url: str, key: str, secret: str, audio_path: Path, diagnostic: bool = False,
                   token: str | None = None, review: bool = False) -> None:
    room_name = "test-" + uuid.uuid4().hex
    if token is None:
        token = (api.AccessToken(key, secret).with_identity("test-speaker")
                 .with_grants(api.VideoGrants(room_join=True, room=room_name))
                 .with_room_config(api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name=AGENT_NAME)]))
                 .to_jwt())
    room = rtc.Room()
    listening = asyncio.Event()
    answer = asyncio.Event()
    card = asyncio.Event()
    first_speech = asyncio.Event()
    reviewed = asyncio.Event()
    timings: dict[str, float] = {}

    @room.on("data_received")
    def received(packet: rtc.DataPacket):
        if packet.topic != "telemetry":
            return
        data = json.loads(packet.data)
        if data.get("type") == "stage" and data.get("data", {}).get("stage") == "listening":
            listening.set()
        if data.get("type") == "transcript" and data.get("data", {}).get("role") == "agent":
            text = data["data"].get("text", "")
            if ("Custom Solution card" if diagnostic else "Open slots") in text:
                answer.set()
        if data.get("type") == "solution" and data.get("data", {}).get("id") == "starting":
            timings["card"] = time.perf_counter()
            card.set()
        if review and data.get("type") == "confirmation" and data.get("data", {}).get("id") and not reviewed.is_set():
            reviewed.set()
            command = {"action": "confirm_speech", "id": data["data"]["id"], "text": "My car won’t start."}
            asyncio.create_task(room.local_participant.publish_data(
                json.dumps(command).encode(), reliable=True, topic="control"))
        if data.get("type") == "stage" and data.get("data", {}).get("stage") == "speaking" and card.is_set():
            timings["speech"] = time.perf_counter()
            first_speech.set()

    try:
        await room.connect(url, token)
        await asyncio.wait_for(listening.wait(), 60)
        audio = np.fromfile(audio_path, dtype=np.int16)
        source = rtc.AudioSource(16000, 1)
        track = rtc.LocalAudioTrack.create_audio_track("test-microphone", source)
        await room.local_participant.publish_track(track, rtc.TrackPublishOptions(
            source=rtc.TrackSource.SOURCE_MICROPHONE))
        for offset in range(0, len(audio), 320):
            samples = audio[offset:offset + 320]
            if len(samples) < 320:
                samples = np.pad(samples, (0, 320 - len(samples)))
            await source.capture_frame(rtc.AudioFrame(data=samples.tobytes(), sample_rate=16000,
                                       num_channels=1, samples_per_channel=320))
        end_of_input = time.perf_counter()
        if review:
            await asyncio.wait_for(reviewed.wait(), 20)
            await asyncio.wait_for(card.wait(), 15)
            await asyncio.wait_for(first_speech.wait(), 15)
            await asyncio.wait_for(answer.wait(), 10)
            print("Speech review, confirmed solution card, transcript and speech start verified.")
            return
        await asyncio.wait_for(answer.wait(), 45)
        if diagnostic:
            await asyncio.wait_for(card.wait(), 5)
            await asyncio.wait_for(first_speech.wait(), 5)
            print(f"Solution card: {max(0, timings['card'] - end_of_input):.2f}s, "
                  f"speech started: {max(0, timings['speech'] - end_of_input):.2f}s after audio submission.")
        print("Voice turn completed with " + ("a vehicle solution card" if diagnostic else "a grounded schedule response")
              + f" ({time.perf_counter() - end_of_input:.2f}s after audio submission).")
    finally:
        await room.disconnect()


def main():
    review = "--review" in sys.argv
    diagnostic = "--diagnostic" in sys.argv or review
    port, tcp, udp = free_port(), free_port(), free_port()
    key, secret = "testkey", "local-test-secret-012345678901234567890123456789"
    config = (f"port: {port}\nrtc:\n  node_ip: 127.0.0.1\n  tcp_port: {tcp}\n"
              f"  udp_port: {udp}\n  use_external_ip: false\nkeys:\n  {key}: {secret}\n")
    processes = []
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with tempfile.TemporaryDirectory() as temporary:
        audio_path = Path(temporary) / "speech.pcm"
        subprocess.run([sys.executable, __file__, "--audio", str(audio_path)] +
                       (["--diagnostic"] if diagnostic else []), check=True, creationflags=flags)
        log_path = Path(temporary) / "services.log"
        env = {**os.environ, "LIVEKIT_URL": f"ws://127.0.0.1:{port}", "LIVEKIT_API_KEY": key,
               "LIVEKIT_API_SECRET": secret, "VOICE_DB_PATH": str(Path(temporary) / "demo.sqlite"),
               "VOICE_DATA_MODE": "demo", "TTS_ENGINE": "piper", "PYTHONUNBUFFERED": "1"}
        if review:
            env["WHISPER_CONFIRM_THRESHOLD"] = "1.0"
        with log_path.open("w", encoding="utf-8") as log:
            try:
                processes.append(subprocess.Popen(
                    [str(ROOT / "bin/livekit-server.exe"), "--bind", "127.0.0.1", "--config-body", config],
                    cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, creationflags=flags))
                time.sleep(2)
                if processes[0].poll() is not None:
                    raise RuntimeError("The local media service did not start.")
                with patch.dict(os.environ, env):
                    import server
                    client = server.app.test_client()
                    assert client.post("/session/check").status_code == 200
                    with patch.dict(os.environ, {"LIVEKIT_API_SECRET": "incorrect-test-secret"}):
                        assert client.post("/session/check").status_code in (401, 403)
                processes.append(subprocess.Popen([sys.executable, "voice_agent.py", "start"], cwd=BACKEND,
                    env=env, stdout=log, stderr=subprocess.STDOUT, creationflags=flags))
                deadline = time.monotonic() + 60
                while "registered worker" not in log_path.read_text(encoding="utf-8", errors="replace"):
                    if processes[-1].poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError("The voice worker did not register.")
                    time.sleep(0.5)
                asyncio.run(run_room(env["LIVEKIT_URL"], key, secret, audio_path, diagnostic, review=review))
            except Exception:
                log.flush()
                print(log_path.read_text(encoding="utf-8", errors="replace")[-6000:])
                raise
            finally:
                for process in reversed(processes):
                    process.terminate()
                    try:
                        process.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--audio":
        generate_audio(Path(sys.argv[2]), "--diagnostic" in sys.argv)
    else:
        main()
