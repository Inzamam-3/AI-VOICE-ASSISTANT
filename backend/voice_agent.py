"""Local LiveKit voice worker. Run with `python voice_agent.py start`."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
import uuid

import httpx
from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import AutoSubscribe, JobContext, JobProcess, WorkerOptions, cli, llm, metrics
from livekit.agents.pipeline import AgentTranscriptionOptions, VoicePipelineAgent
from livekit.plugins import silero

from db_driver import DatabaseDriver
from grounded_llm import GroundedLLM, IntentClassifier, sentence_stream
from grounding import CLARIFY, GroundedOperations
from local_plugins import LocalFasterWhisperSTT, LocalKokoroTTS, LocalPiperTTS, StreamingWhisperSTT, TelemetryBus
from runtime_config import AGENT_NAME
from diagnostics import get_solution
from turn_tasks import TurnTasks

load_dotenv()
logger = logging.getLogger("voice-agent")
WELCOME = "Welcome to Torque Studio. Tell me what your car is doing, or ask about a schedule or delivery."


def display_text(text: str) -> str:
    """Remove source identifiers and media timecodes from displayed transcripts."""
    text = re.sub(r"https?://\S+", "[link]", text, flags=re.I)
    text = re.sub(r"\b(?:timestamps?|chapters?|video|tutorial)\b",
                  "reference", text, flags=re.I)
    return re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\b(?!\s*[ap]m\b)", "time", text, flags=re.I)


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load(
        min_speech_duration=0.12, min_silence_duration=0.35,
        prefix_padding_duration=0.35, activation_threshold=0.5,
    )
    whisper = LocalFasterWhisperSTT()
    whisper.warm_up()
    proc.userdata["whisper"] = whisper
    voice = LocalKokoroTTS() if os.getenv("TTS_ENGINE", "piper").lower() == "kokoro" else LocalPiperTTS()
    voice.warm_up()
    proc.userdata["voice"] = voice


async def entrypoint(ctx: JobContext) -> None:
    await ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)
    participant = await ctx.wait_for_participant()
    bus = TelemetryBus(ctx.room, asyncio.get_running_loop())
    active_timings: dict[str, tuple[str, float]] = {}

    def timing_start(stage: str) -> None:
        identifier = str(uuid.uuid4())
        active_timings[stage] = (identifier, time.perf_counter())
        bus.send("timing", {"stage": stage, "state": "start", "id": identifier})

    def timing_end(stage: str, cancelled: bool = False) -> None:
        entry = active_timings.pop(stage, None)
        if entry:
            identifier, started = entry
            bus.send("timing", {"stage": stage, "state": "cancel" if cancelled else "end",
                                "id": identifier, "duration_ms": (time.perf_counter() - started) * 1000})

    def emit(kind: str, data: dict) -> None:
        if kind == "transcript":
            data = {k: v for k, v in data.items() if k in ("id", "role", "text", "is_final", "confidence", "input")}
            if isinstance(data.get("text"), str):
                data["text"] = display_text(data["text"])
        elif kind == "stage":
            data = {"stage": data.get("stage")}
        elif kind == "confirmation":
            data = {"id": data.get("id", ""), "text": display_text(str(data.get("text", ""))[:500]),
                    "confidence": data.get("confidence")}
        elif kind == "tts_start":
            timing_start("tts")
            return
        elif kind == "timing":
            if data.get("stage") not in ("stt", "llm") or data.get("state") not in ("start", "end", "cancel"):
                return
            data = {k: v for k, v in data.items() if k in ("stage", "state", "id", "duration_ms")}
        elif kind == "solution":
            solution = get_solution(str(data.get("id", "")))
            if not solution:
                return
            data = solution.public()
        else:
            return
        bus.send(kind, data)

    client = httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=3.0))
    model = GroundedLLM(GroundedOperations(DatabaseDriver()), IntentClassifier(client), emit)
    last_text = ""
    stopped_at: float | None = None
    turn = 0
    pending: tuple[str, str, float] | None = None
    tasks = TurnTasks()

    def schedule(coro) -> None:
        tasks.schedule(coro)

    def cancel_pending(*, interrupt: bool = False) -> None:
        nonlocal pending
        if interrupt:
            tasks.interrupt(agent.interrupt)
        else:
            tasks.cancel()
        if pending:
            logger.info("Speech review cleared")
            pending = None
            emit("confirmation", {})

    def transcript(role: str, text: str, *, final: bool = True, **extra) -> None:
        emit("transcript", {"id": str(uuid.uuid4()), "role": role, "text": text,
                            "is_final": final, "timestamp": time.time(), **extra})

    def stt_meta(meta: dict) -> None:
        nonlocal pending
        logger.info("Speech decision=%s score=%.2f decode_ms=%.1f", meta.get("decision", "repeat"),
                    meta.get("confidence", 0.0), meta.get("stt_ms", 0.0))
        if meta.get("reason") == "silence_skipped":
            return
        if meta.get("decision") == "accept":
            transcript("user", meta["text"], confidence=meta["confidence"], input="voice")
        elif meta.get("decision") == "confirm":
            identifier = str(uuid.uuid4())
            pending = (identifier, str(meta["text"])[:500], time.monotonic() + 90)
            emit("confirmation", {"id": identifier, "text": pending[1], "confidence": meta["confidence"]})
            emit("stage", {"stage": "clarifying"})
            schedule(agent.say("Please confirm or edit the transcript before I answer.", allow_interruptions=True))
        else:
            emit("confirmation", {})
            emit("stage", {"stage": "clarifying"})
            schedule(agent.say(CLARIFY.text, allow_interruptions=True))

    vad = ctx.proc.userdata["vad"]
    whisper: LocalFasterWhisperSTT = ctx.proc.userdata["whisper"]
    whisper.set_meta_callback(stt_meta)
    stt = StreamingWhisperSTT(whisper_stt=whisper, vad=vad, on_event=emit)
    agent = VoicePipelineAgent(
        vad=vad, stt=stt, llm=model, tts=ctx.proc.userdata["voice"],
        chat_ctx=llm.ChatContext(), allow_interruptions=True,
        interrupt_speech_duration=0.35, interrupt_min_words=0,
        min_endpointing_delay=0.2, max_endpointing_delay=1.0,
        preemptive_synthesis=False,
        transcription=AgentTranscriptionOptions(user_transcription=False, agent_transcription=False),
    )

    def stage(value: str) -> None:
        emit("stage", {"stage": value, "timestamp": time.time()})

    @agent.on("user_started_speaking")
    def user_start() -> None:
        cancel_pending(interrupt=True)
        timing_end("tts", cancelled=True)
        timing_end("mic", cancelled=True)
        timing_start("mic")
        stage("listening")

    @agent.on("user_stopped_speaking")
    def user_stop() -> None:
        nonlocal stopped_at, turn
        turn += 1
        stopped_at = time.perf_counter()
        timing_end("mic")
        stage("transcribing")

    @agent.on("user_speech_committed")
    def user_committed(message: llm.ChatMessage) -> None:
        nonlocal last_text
        if isinstance(message.content, str):
            last_text = message.content
            stage("thinking")

    @agent.on("agent_started_speaking")
    def agent_start() -> None:
        nonlocal stopped_at
        timing_end("tts")
        stage("speaking")
        if stopped_at is not None:
            logger.debug("Turn %d end_to_audio_ms=%.1f", turn, (time.perf_counter() - stopped_at) * 1000)
            stopped_at = None

    @agent.on("agent_stopped_speaking")
    def agent_stop() -> None:
        stage("listening")

    @agent.on("agent_speech_interrupted")
    def interrupted() -> None:
        stage("listening")

    @agent.on("agent_speech_committed")
    def agent_committed(message: llm.ChatMessage) -> None:
        if isinstance(message.content, str) and message.content.strip():
            transcript("agent", message.content.strip())

    @agent.on("metrics_collected")
    def measured(event: metrics.AgentMetrics) -> None:
        if isinstance(event, metrics.PipelineSTTMetrics):
            logger.debug("STT duration_ms=%.1f", event.duration * 1000)
        elif isinstance(event, metrics.PipelineTTSMetrics):
            logger.debug("TTS first_byte_ms=%.1f", max(0, event.ttfb) * 1000)

    async def text_query(text: str) -> None:
        nonlocal last_text
        text = text.strip()[:500]
        if not text:
            return
        last_text = text
        agent.interrupt()
        transcript("user", text, confidence=1.0, input="typed")
        stage("thinking")
        answer = await model.resolve(text)
        timing_start("tts")
        transcript("agent", answer)
        await agent.say(sentence_stream(answer), allow_interruptions=True, add_to_chat_ctx=False)

    @ctx.room.on("data_received")
    def received(packet: rtc.DataPacket) -> None:
        if packet.topic != "control" or not packet.participant or packet.participant.identity != participant.identity:
            return
        try:
            payload = json.loads(packet.data)
        except (ValueError, TypeError):
            return
        if not isinstance(payload, dict):
            return
        action = payload.get("action")
        if action == "speech_profile":
            stt.set_profile(payload.get("profile"))
            # The first listening event can precede the browser's data listener.
            bus.send("ready", {})
            return
        if action in ("interrupt", "retry_last", "text_query", "relisten", "confirm_speech"):
            logger.debug("Voice control received action=%s pending_review=%s", action, bool(pending))
        if action == "interrupt":
            cancel_pending(interrupt=True)
            timing_end("tts", cancelled=True)
            stage("listening")
        elif action == "retry_last" and last_text:
            cancel_pending()
            schedule(text_query(last_text))
        elif action == "text_query" and isinstance(payload.get("text"), str):
            cancel_pending()
            schedule(text_query(payload["text"]))
        elif action == "relisten":
            cancel_pending(interrupt=True)
            stage("listening")
        elif action == "confirm_speech":
            if not pending or payload.get("id") != pending[0]:
                return
            identifier, original, expires = pending
            edited = payload.get("text", original)
            cancel_pending()
            if time.monotonic() <= expires and isinstance(edited, str) and 0 < len(edited.strip()) <= 500:
                schedule(text_query(edited))
            else:
                stage("listening")

    async def cleanup() -> None:
        await tasks.close()
        await client.aclose()

    ctx.add_shutdown_callback(cleanup)
    agent.start(ctx.room, participant)
    stage("listening")
    await agent.say(WELCOME, allow_interruptions=True)


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint, prewarm_fnc=prewarm,
                              agent_name=AGENT_NAME,
                              port=0,
                              num_idle_processes=max(0, int(os.getenv("VOICE_IDLE_PROCESSES", "1"))),
                              initialize_process_timeout=120.0))
