"""Local LiveKit voice worker. Run with `python agent.py dev`."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time

import httpx
from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import AutoSubscribe, JobContext, JobProcess, WorkerOptions, cli, llm, metrics
from livekit.agents.pipeline import AgentTranscriptionOptions, VoicePipelineAgent
from livekit.plugins import silero

from db_driver import DatabaseDriver
from grounded_llm import GroundedLLM, IntentClassifier
from grounding import CLARIFY, GroundedOperations
from local_plugins import LocalFasterWhisperSTT, LocalKokoroTTS, LocalPiperTTS, StreamingWhisperSTT, TelemetryBus
from runtime_config import AGENT_NAME

load_dotenv()
logger = logging.getLogger("voice-agent")
WELCOME = "Welcome to Service Studio. I can check schedules, deliveries, services, and vehicles. How can I help?"


def display_text(text: str) -> str:
    """Remove source identifiers and media timecodes from displayed transcripts."""
    text = re.sub(r"https?://\S+", "[link]", text, flags=re.I)
    text = re.sub(r"\b(?:youtube|you\s+tube|youtu\.be|tech\s+with\s+tim|timestamps?|chapters?|video|tutorial)\b",
                  "reference", text, flags=re.I)
    return re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\b(?!\s*[ap]m\b)", "time", text, flags=re.I)


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load(
        min_speech_duration=0.12, min_silence_duration=0.45,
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

    def emit(kind: str, data: dict) -> None:
        if kind == "transcript":
            data = {k: v for k, v in data.items() if k in ("id", "role", "text", "is_final")}
            if isinstance(data.get("text"), str):
                data["text"] = display_text(data["text"])
        elif kind == "stage":
            data = {"stage": data.get("stage")}
        else:
            return
        bus.send(kind, data)

    client = httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=3.0))
    model = GroundedLLM(GroundedOperations(DatabaseDriver()), IntentClassifier(client), emit)
    last_text = ""
    stopped_at: float | None = None
    turn = 0
    tasks: set[asyncio.Task] = set()

    def schedule(coro) -> None:
        task = asyncio.create_task(coro)
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    def transcript(role: str, text: str, *, final: bool = True, **extra) -> None:
        emit("transcript", {"id": f"{role}-{time.time_ns()}", "role": role, "text": text,
                            "is_final": final, "timestamp": time.time(), **extra})

    def stt_meta(meta: dict) -> None:
        if meta.get("reason") == "silence_skipped":
            return
        if meta.get("accepted"):
            transcript("user", meta["text"], confidence=meta["confidence"], stt_ms=meta["stt_ms"])
        else:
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
        min_endpointing_delay=0.35, max_endpointing_delay=2.0,
        preemptive_synthesis=False,
        transcription=AgentTranscriptionOptions(user_transcription=False, agent_transcription=False),
    )

    def stage(value: str) -> None:
        emit("stage", {"stage": value, "timestamp": time.time()})

    @agent.on("user_started_speaking")
    def user_start() -> None:
        stage("listening")

    @agent.on("user_stopped_speaking")
    def user_stop() -> None:
        nonlocal stopped_at, turn
        turn += 1
        stopped_at = time.perf_counter()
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
        await agent.say(answer, allow_interruptions=True)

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
        if action == "interrupt":
            agent.interrupt()
            stage("listening")
        elif action == "retry_last" and last_text:
            schedule(text_query(last_text))
        elif action == "text_query" and isinstance(payload.get("text"), str):
            schedule(text_query(payload["text"]))

    async def cleanup() -> None:
        for task in tasks:
            task.cancel()
        await client.aclose()

    ctx.add_shutdown_callback(cleanup)
    agent.start(ctx.room, participant)
    stage("listening")
    await agent.say(WELCOME, allow_interruptions=True)


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint, prewarm_fnc=prewarm,
                              agent_name=AGENT_NAME,
                              num_idle_processes=int(os.getenv("VOICE_IDLE_PROCESSES", "0")),
                              initialize_process_timeout=120.0))
