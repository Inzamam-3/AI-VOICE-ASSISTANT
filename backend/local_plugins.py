from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
import time
import threading
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, AsyncIterable, Callable, Optional

import numpy as np
from faster_whisper import WhisperModel
from livekit import rtc
from livekit.agents import APIConnectOptions, stt, tts, utils, vad as lk_vad
from piper_tts import PiperVoice

from speech_policy import AUTOMOTIVE_HOTWORDS, SPEECH_PROFILES, profile_hints, speech_decision

logger = logging.getLogger("local-plugins")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_WHISPER_DIR = PROJECT_ROOT / "models" / "whisper"
DEFAULT_PIPER_MODEL = PROJECT_ROOT / "models" / "piper" / "en_US-lessac-medium.onnx"
DEFAULT_KOKORO_MODEL = PROJECT_ROOT / "models" / "kokoro" / "kokoro-v1.0.int8.onnx"
DEFAULT_KOKORO_VOICES = PROJECT_ROOT / "models" / "kokoro" / "voices-v1.0.bin"

DEFAULT_WHISPER_PROMPT = "An automotive service conversation about car symptoms and workshop appointments."

HALLUCINATION_PHRASES = {
    "thank you",
    "thank you.",
    "thanks for watching",
    "thanks for watching.",
    "thank you for watching.",
    "please subscribe.",
    "bye.",
    "you",
    "you.",
    "...",
    ".",
}

TranscriptCallback = Callable[[dict[str, Any]], None]
EventCallback = Callable[[str, dict[str, Any]], None]


def _resample_to_16k_mono(frame: rtc.AudioFrame) -> np.ndarray:
    """Convert a LiveKit AudioFrame into 16 kHz mono float32 samples for Whisper."""
    pcm = np.frombuffer(frame.data, dtype=np.int16).astype(np.float32) / 32768.0
    if frame.num_channels > 1:
        pcm = pcm.reshape(-1, frame.num_channels).mean(axis=1)
    if frame.sample_rate != 16000:
        # Downmix before resampling. The resampler expects its configured channel count.
        mono = (np.clip(pcm, -1, 32767 / 32768) * 32768).astype(np.int16)
        frame = rtc.AudioFrame(data=mono.tobytes(), sample_rate=frame.sample_rate,
                               num_channels=1, samples_per_channel=len(mono))
        resampler = rtc.AudioResampler(
            input_rate=frame.sample_rate,
            output_rate=16000,
            num_channels=1,
        )
        frames = resampler.push(frame)
        frames.extend(resampler.flush())
        if not frames:
            return np.array([], dtype=np.float32)
        frame = utils.merge_frames(frames)
        pcm = np.frombuffer(frame.data, dtype=np.int16).astype(np.float32) / 32768.0
    return pcm


def _rms_energy(audio: np.ndarray) -> float:
    if audio.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(audio))))


def preview_frames(frames: list[rtc.AudioFrame], seconds: float = 4.0) -> list[rtc.AudioFrame]:
    """Bound preview decoding work while retaining the full final utterance."""
    selected: list[rtc.AudioFrame] = []
    duration = 0.0
    for frame in reversed(frames):
        selected.append(frame)
        duration += frame.samples_per_channel / frame.sample_rate
        if duration >= seconds:
            break
    return list(reversed(selected))


def _is_repetitive_hallucination(text: str) -> bool:
    tokens = re.findall(r"[^\W_]+", text.lower())
    if len(tokens) < 4:
        return False
    counts = Counter(tokens)
    most_common_count = counts.most_common(1)[0][1]
    if most_common_count >= 3 and most_common_count / len(tokens) >= 0.45:
        return True
    unique_ratio = len(counts) / len(tokens)
    return len(tokens) >= 6 and unique_ratio <= 0.4


def evaluate_transcript(
    *,
    text: str,
    avg_logprob: float,
    no_speech_prob: float,
    compression_ratio: float,
    rms: float,
    audio_duration: float,
) -> tuple[bool, float, str]:
    """Return (accepted, confidence_0_to_1, reason)."""
    clean = text.strip()
    confidence = max(0.0, min(1.0, math.exp(avg_logprob))) if avg_logprob <= 0 else 1.0

    if not clean:
        return False, 0.0, "empty_transcript"
    if rms < 0.006:
        return False, confidence, "low_audio_energy"
    if no_speech_prob > 0.65:
        return False, confidence, f"high_no_speech_prob ({no_speech_prob:.2f})"
    if compression_ratio > 2.4:
        return False, confidence, f"high_compression_ratio ({compression_ratio:.2f})"
    if clean.lower() in HALLUCINATION_PHRASES and audio_duration < 2.2:
        return False, confidence, "known_silence_hallucination"
    if _is_repetitive_hallucination(clean):
        return False, min(confidence, 0.35), "repetitive_hallucination"
    if confidence < 0.45:
        return False, confidence, f"low_confidence (logprob={avg_logprob:.2f})"

    # Guard against short meaningless numeric/punctuation fragments like "39."
    alnum = "".join(char for char in clean if char.isalnum())
    if len(alnum) <= 2 and avg_logprob < -0.55:
        return False, confidence, "too_short_low_confidence"
    if re.fullmatch(r"[\d\s.,!?-]+", clean) and len(alnum) < 4 and avg_logprob < -0.4:
        return False, confidence, "ambiguous_short_number"

    return True, round(confidence, 3), "ok"


class LocalFasterWhisperSTT(stt.STT):
    """High-accuracy offline STT with confidence scoring and hallucination guards."""

    def __init__(
        self,
        model_size: str | None = None,
        device: str = "cpu",
        compute_type: str = "int8",
        download_root: str | None = None,
        language: str | None = None,
        initial_prompt: str | None = None,
        on_transcript_meta: Optional[TranscriptCallback] = None,
    ) -> None:
        super().__init__(
            capabilities=stt.STTCapabilities(streaming=False, interim_results=False)
        )
        self._model_size = model_size or os.getenv("WHISPER_MODEL", "base.en")
        configured_language = (language or os.getenv("WHISPER_LANGUAGE", "en")).strip().lower() or "en"
        if self._model_size.endswith(".en") and configured_language != "en":
            raise ValueError("English-only Whisper models require WHISPER_LANGUAGE=en. Use a multilingual model for other languages.")
        if configured_language != "auto" and not re.fullmatch(r"[a-z]{2,3}", configured_language):
            raise ValueError("Set WHISPER_LANGUAGE to a Whisper language code or auto.")
        self._language = None if configured_language == "auto" else configured_language
        self._initial_prompt = initial_prompt or os.getenv(
            "WHISPER_PROMPT", DEFAULT_WHISPER_PROMPT
        )
        self._on_transcript_meta = on_transcript_meta
        self._hotwords = os.getenv("WHISPER_HOTWORDS", AUTOMOTIVE_HOTWORDS).strip()[:700]
        try:
            self._final_beam_size = max(1, min(5, int(os.getenv("WHISPER_FINAL_BEAM_SIZE", "1"))))
        except ValueError:
            self._final_beam_size = 1
        # CTranslate2 inference is serialized per model. Interim work must never
        # queue behind a final decode.
        self._inference_lock = threading.Lock()
        root = download_root or str(DEFAULT_WHISPER_DIR)
        os.makedirs(root, exist_ok=True)
        has_local_cache = any(
            Path(root).glob(f"models--*faster-whisper-{self._model_size}*")
        )
        cpu_threads = max(2, min(os.cpu_count() or 4, 8))
        logger.info(
            "Loading faster-whisper '%s' (local_only=%s, threads=%d)...",
            self._model_size,
            has_local_cache,
            cpu_threads,
        )
        self._model = WhisperModel(
            self._model_size,
            device=device,
            compute_type=compute_type,
            cpu_threads=cpu_threads,
            download_root=root,
            local_files_only=has_local_cache,
        )

    def set_meta_callback(self, cb: Optional[TranscriptCallback]) -> None:
        self._on_transcript_meta = cb

    def warm_up(self) -> None:
        dummy = np.zeros(16000 // 2, dtype=np.float32)
        list(
            self._model.transcribe(
                dummy,
                language=self._language,
                beam_size=1,
                temperature=0.0,
                vad_filter=False,
            )[0]
        )

    def _transcribe_sync(
        self, audio: np.ndarray, language: str | None, *, is_interim: bool = False,
        hotwords: str | None = None
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        if not self._inference_lock.acquire(blocking=not is_interim):
            return {"text": "", "accepted": False, "is_final": False}
        try:
            segments, info = self._model.transcribe(
                audio, language=language, beam_size=1 if is_interim else self._final_beam_size,
                best_of=1, temperature=0.0, condition_on_previous_text=False,
                vad_filter=False, initial_prompt=self._initial_prompt,
                hotwords=hotwords or self._hotwords or None,
                without_timestamps=True,
            )
            segs = list(segments)
        finally:
            self._inference_lock.release()
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        text = " ".join(seg.text.strip() for seg in segs if seg.text.strip()).strip()
        if segs:
            avg_logprob = sum(seg.avg_logprob for seg in segs) / len(segs)
            no_speech_prob = max(seg.no_speech_prob for seg in segs)
            compression_ratio = max(seg.compression_ratio for seg in segs)
        else:
            avg_logprob = -5.0
            no_speech_prob = 1.0
            compression_ratio = 0.0

        rms = _rms_energy(audio)
        audio_duration = len(audio) / 16000.0
        accepted, confidence, reason = evaluate_transcript(
            text=text,
            avg_logprob=avg_logprob,
            no_speech_prob=no_speech_prob,
            compression_ratio=compression_ratio,
            rms=rms,
            audio_duration=audio_duration,
        )
        meta = {
            "text": text,
            "confidence": confidence,
            "avg_logprob": round(avg_logprob, 3),
            "no_speech_prob": round(no_speech_prob, 3),
            "compression_ratio": round(compression_ratio, 3),
            "rms": round(rms, 4),
            "audio_duration_ms": round(audio_duration * 1000, 0),
            "stt_ms": elapsed_ms,
            "accepted": accepted,
            "reason": reason,
            "is_final": not is_interim,
            "model": self._model_size,
            "language": info.language,
        }
        meta["decision"] = speech_decision(meta)
        return meta

    async def recognize_interim(
        self, buffer: utils.AudioBuffer, *, language: str | None = None, hotwords: str | None = None
    ) -> dict[str, Any]:
        merged = utils.merge_frames(buffer)
        audio = _resample_to_16k_mono(merged)
        if audio.size < 4800 or _rms_energy(audio) < 0.008:
            return {"text": "", "confidence": 0.0, "is_final": False, "accepted": False}
        return await asyncio.to_thread(
            self._transcribe_sync, audio, language or self._language, is_interim=True, hotwords=hotwords
        )

    async def _recognize_impl(
        self,
        buffer: utils.AudioBuffer,
        *,
        language: str | None,
        conn_options: APIConnectOptions,
    ) -> stt.SpeechEvent:
        lang = language or self._language
        req_id = str(uuid.uuid4())
        meta = await self.transcribe_buffer(buffer, lang)
        meta["id"] = req_id
        if self._on_transcript_meta:
            self._on_transcript_meta(meta)
        return self.final_event(meta, lang, req_id)

    async def transcribe_buffer(self, buffer: utils.AudioBuffer, language: str | None,
                                hotwords: str | None = None) -> dict[str, Any]:
        audio = _resample_to_16k_mono(utils.merge_frames(buffer))

        if audio.size < 3200 or _rms_energy(audio) < 0.006:
            return {
                "text": "",
                "confidence": 0.0,
                "avg_logprob": -5.0,
                "no_speech_prob": 1.0,
                "compression_ratio": 0.0,
                "rms": round(_rms_energy(audio), 4),
                "stt_ms": 0.0,
                "accepted": False,
                "reason": "silence_skipped",
                "is_final": True,
                "model": self._model_size,
                "decision": "repeat",
            }
        return await asyncio.to_thread(self._transcribe_sync, audio, language, is_interim=False, hotwords=hotwords)

    @staticmethod
    def final_event(meta: dict[str, Any], lang: str | None, req_id: str) -> stt.SpeechEvent:
        if meta.get("decision") != "accept":
            return stt.SpeechEvent(
                type=stt.SpeechEventType.FINAL_TRANSCRIPT,
                request_id=req_id,
                alternatives=[],
            )

        return stt.SpeechEvent(
            type=stt.SpeechEventType.FINAL_TRANSCRIPT,
            request_id=req_id,
            alternatives=[
                stt.SpeechData(
                    language=lang or meta.get("language") or "en",
                    text=meta["text"],
                    confidence=meta["confidence"],
                )
            ],
        )


class StreamingWhisperStream(stt.RecognizeStream):
    """Streaming VAD-backed STT stream emitting interim transcripts during speech."""

    def __init__(
        self,
        *,
        owner: StreamingWhisperSTT,
        whisper_stt: LocalFasterWhisperSTT,
        vad: lk_vad.VAD,
        language: str | None,
        conn_options: APIConnectOptions,
        on_event: Optional[EventCallback] = None,
        preferences: Callable[[], tuple[str | None, str]] | None = None,
    ) -> None:
        super().__init__(stt=owner, conn_options=conn_options)
        self._whisper = whisper_stt
        self._vad_stream = vad.stream()
        self._language = language
        self._on_event = on_event
        self._preferences = preferences
        self._active_frames: list[rtc.AudioFrame] = []
        self._speaking = False
        self._last_interim_ts = 0.0
        self._interim_busy = False
        self._speech_epoch = 0
        self._active_seconds = 0.0

    def _emit_ui(self, kind: str, payload: dict[str, Any]) -> None:
        if self._on_event:
            self._on_event(kind, payload)

    async def _run_interim(self, frames: list[rtc.AudioFrame], epoch: int) -> None:
        self._interim_busy = True
        try:
            language, hints = self._preferences() if self._preferences else (self._language, "")
            res = await self._whisper.recognize_interim(frames, language=language, hotwords=hints)
            if not self._speaking or epoch != self._speech_epoch:
                return
            text = res.get("text", "").strip()
            if text and (res.get("accepted") or res.get("decision") == "confirm"):
                if res.get("accepted"):
                    self._event_ch.send_nowait(
                        stt.SpeechEvent(
                            type=stt.SpeechEventType.INTERIM_TRANSCRIPT,
                            alternatives=[
                                stt.SpeechData(
                                    language=language or "en",
                                    text=text,
                                    confidence=float(res.get("confidence", 0.0)),
                                )
                            ],
                        )
                    )
                self._emit_ui(
                    "transcript",
                    {
                        "id": f"interim-{epoch}",
                        "role": "user",
                        "text": text,
                        "is_final": False,
                        "confidence": res.get("confidence", 0.0),
                        "reason": "interim",
                        "timestamp": time.time(),
                    },
                )
        except Exception as exc:
            logger.debug("Interim STT skipped: %s", exc)
        finally:
            self._interim_busy = False

    async def _run(self) -> None:
        interim_tasks: set[asyncio.Task[None]] = set()
        final_queue: asyncio.Queue[tuple[int, list[rtc.AudioFrame]] | None] = asyncio.Queue(maxsize=4)

        async def _forward_input() -> None:
            async for item in self._input_ch:
                if isinstance(item, self._FlushSentinel):
                    self._vad_stream.flush()
                    continue
                self._vad_stream.push_frame(item)
            self._vad_stream.end_input()

        async def _decode_finals() -> None:
            while (item := await final_queue.get()) is not None:
                epoch, frames = item
                if epoch != self._speech_epoch:
                    continue
                lang, hints = self._preferences() if self._preferences else (self._language, "")
                lang = lang or self._whisper._language
                identifier = str(uuid.uuid4())
                started = time.perf_counter()
                self._emit_ui("timing", {"stage": "stt", "state": "start", "id": identifier})
                try:
                    meta = await self._whisper.transcribe_buffer(frames, lang, hints)
                except asyncio.CancelledError:
                    self._emit_ui("timing", {"stage": "stt", "state": "cancel", "id": identifier})
                    raise
                except Exception:
                    logger.exception("Final speech decoding failed")
                    meta = {"text": "", "confidence": 0.0, "accepted": False,
                            "reason": "decode_failed", "decision": "repeat", "stt_ms": 0.0}
                self._emit_ui("timing", {"stage": "stt",
                    "state": "end" if epoch == self._speech_epoch else "cancel", "id": identifier,
                    "duration_ms": (time.perf_counter() - started) * 1000})
                # A newer utterance supersedes an old decode, including its UI events.
                if epoch != self._speech_epoch:
                    continue
                meta["id"] = str(uuid.uuid4())
                if self._whisper._on_transcript_meta:
                    self._whisper._on_transcript_meta(meta)
                event = self._whisper.final_event(meta, lang, meta["id"])
                if event.alternatives and event.alternatives[0].text:
                    self._event_ch.send_nowait(event)

        async def _consume_vad() -> None:
            async for ev in self._vad_stream:
                if ev.type == lk_vad.VADEventType.START_OF_SPEECH:
                    self._speaking = True
                    self._speech_epoch += 1
                    # Silero includes prefix padding, preserving the first phonemes.
                    self._active_frames = list(ev.frames or [])
                    self._active_seconds = sum(f.samples_per_channel / f.sample_rate for f in self._active_frames)
                    self._last_interim_ts = time.perf_counter()
                    self._event_ch.send_nowait(
                        stt.SpeechEvent(type=stt.SpeechEventType.START_OF_SPEECH)
                    )
                    self._emit_ui("stage", {"stage": "listening", "timestamp": time.time()})
                elif ev.type == lk_vad.VADEventType.INFERENCE_DONE and self._speaking:
                    for frame in ev.frames or []:
                        self._active_frames.append(frame)
                        self._active_seconds += frame.samples_per_channel / frame.sample_rate
                    if self._active_seconds > 5:
                        self._active_frames = preview_frames(self._active_frames)
                        self._active_seconds = sum(f.samples_per_channel / f.sample_rate for f in self._active_frames)
                    now = time.perf_counter()
                    if (self._active_seconds >= 0.8 and not self._interim_busy
                            and now - self._last_interim_ts >= 0.85):
                        self._last_interim_ts = now
                        self._interim_busy = True
                        task = asyncio.create_task(self._run_interim(preview_frames(self._active_frames), self._speech_epoch))
                        interim_tasks.add(task)
                        task.add_done_callback(interim_tasks.discard)
                elif ev.type == lk_vad.VADEventType.END_OF_SPEECH:
                    self._speaking = False
                    self._active_frames = []
                    self._event_ch.send_nowait(
                        stt.SpeechEvent(type=stt.SpeechEventType.END_OF_SPEECH)
                    )
                    self._emit_ui("stage", {"stage": "transcribing", "timestamp": time.time()})

                    if ev.frames:
                        await final_queue.put((self._speech_epoch, list(ev.frames)))
            await final_queue.put(None)

        tasks = [
            asyncio.create_task(_forward_input(), name="whisper_forward_input"),
            asyncio.create_task(_consume_vad(), name="whisper_consume_vad"),
            asyncio.create_task(_decode_finals(), name="whisper_decode_finals"),
        ]
        try:
            await asyncio.gather(*tasks)
        finally:
            await utils.aio.gracefully_cancel(*tasks)
            if interim_tasks:
                await utils.aio.gracefully_cancel(*interim_tasks)


class StreamingWhisperSTT(stt.STT):
    """Streaming STT combining Silero VAD with interim + final faster-whisper decoding."""

    def __init__(
        self,
        *,
        whisper_stt: LocalFasterWhisperSTT,
        vad: lk_vad.VAD,
        on_event: Optional[EventCallback] = None,
    ) -> None:
        super().__init__(
            capabilities=stt.STTCapabilities(streaming=True, interim_results=True)
        )
        self._whisper = whisper_stt
        self._vad = vad
        self._on_event = on_event
        self._profile: str | None = None

    def set_profile(self, profile: object) -> bool:
        if profile == "server":
            self._profile = None
            return True
        if not isinstance(profile, str) or profile not in SPEECH_PROFILES:
            return False
        self._profile = profile
        return True

    def _preferences(self, language: str | None) -> tuple[str | None, str]:
        return ("en" if self._profile else language or self._whisper._language,
                profile_hints(self._profile, self._whisper._hotwords))

    def set_event_callback(self, cb: Optional[EventCallback]) -> None:
        self._on_event = cb

    async def _recognize_impl(
        self,
        buffer: utils.AudioBuffer,
        *,
        language: str | None,
        conn_options: APIConnectOptions,
    ) -> stt.SpeechEvent:
        return await self._whisper._recognize_impl(
            buffer, language=language, conn_options=conn_options
        )

    def stream(
        self,
        *,
        language: str | None = None,
        conn_options: APIConnectOptions = APIConnectOptions(),
    ) -> StreamingWhisperStream:
        return StreamingWhisperStream(
            owner=self,
            whisper_stt=self._whisper,
            vad=self._vad,
            language=language,
            conn_options=conn_options,
            on_event=self._on_event,
            preferences=lambda: self._preferences(language),
        )


class _PiperChunkedStream(tts.ChunkedStream):
    """Low-latency streaming chunk synthesizer powered by Piper VITS ONNX."""

    def __init__(
        self,
        *,
        tts_instance: LocalPiperTTS,
        input_text: str,
        conn_options: Optional[APIConnectOptions] = None,
    ) -> None:
        self._voice = tts_instance._voice
        super().__init__(
            tts=tts_instance,
            input_text=input_text,
            conn_options=conn_options,
        )

    async def _run(self) -> None:
        text = self._input_text.strip()
        if not text:
            return
        # Clean stray markdown characters so voice output stays natural
        clean_text = re.sub(r"[*_`#]+", "", text).strip()
        if not clean_text:
            return

        loop = asyncio.get_running_loop()
        req_id = str(uuid.uuid4())
        q: asyncio.Queue[Optional[rtc.AudioFrame]] = asyncio.Queue()
        stopped = threading.Event()

        def _produce() -> None:
            try:
                for chunk in self._voice.synthesize(clean_text):
                    if stopped.is_set():
                        break
                    raw = chunk.audio_int16_bytes
                    if not raw:
                        continue
                    frame = rtc.AudioFrame(
                        data=raw,
                        sample_rate=chunk.sample_rate,
                        num_channels=chunk.sample_channels,
                        samples_per_channel=len(raw) // (2 * chunk.sample_channels),
                    )
                    loop.call_soon_threadsafe(q.put_nowait, frame)
            finally:
                loop.call_soon_threadsafe(q.put_nowait, None)

        producer = asyncio.create_task(asyncio.to_thread(_produce))
        first = True
        try:
            while True:
                frame = await q.get()
                if frame is None:
                    break
                self._event_ch.send_nowait(
                    tts.SynthesizedAudio(
                        frame=frame,
                        request_id=req_id,
                        is_final=False,
                        delta_text=clean_text if first else "",
                    )
                )
                first = False
        finally:
            stopped.set()
            # A running native synthesis call cannot be interrupted mid-call.
            # Do not hold up barge-in while it finishes in the background.
            if producer.done():
                await producer
            else:
                def finished(task: asyncio.Task) -> None:
                    if not task.cancelled() and task.exception():
                        logger.debug("Canceled speech synthesis ended with an error: %s", task.exception())
                producer.add_done_callback(finished)


class LocalPiperTTS(tts.TTS):
    """Fast local CPU neural TTS (~30x faster than real-time)."""

    def __init__(self, *, model_path: str | None = None) -> None:
        resolved_model = model_path or os.getenv("PIPER_MODEL_PATH") or str(DEFAULT_PIPER_MODEL)
        logger.info("Loading Piper ONNX TTS (%s)...", resolved_model)
        self._voice = PiperVoice.load(resolved_model)
        sample_rate = getattr(self._voice.config, "sample_rate", 22050)
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=sample_rate,
            num_channels=1,
        )

    def warm_up(self) -> None:
        next(iter(self._voice.synthesize("Ready.")), None)

    def synthesize(
        self,
        text: str,
        *,
        conn_options: Optional[APIConnectOptions] = None,
    ) -> tts.ChunkedStream:
        return _PiperChunkedStream(
            tts_instance=self,
            input_text=text,
            conn_options=conn_options,
        )


class _KokoroChunkedStream(tts.ChunkedStream):
    """Optional Kokoro ONNX fallback stream."""

    def __init__(
        self,
        *,
        tts_instance: LocalKokoroTTS,
        input_text: str,
        conn_options: Optional[APIConnectOptions] = None,
    ) -> None:
        self._kokoro = tts_instance._kokoro
        self._voice = tts_instance._voice
        self._speed = tts_instance._speed
        self._lang = tts_instance._lang
        super().__init__(
            tts=tts_instance,
            input_text=input_text,
            conn_options=conn_options,
        )

    async def _run(self) -> None:
        text = self._input_text.strip()
        if not text:
            return
        samples, sample_rate = await asyncio.to_thread(
            self._kokoro.create,
            text,
            voice=self._voice,
            speed=self._speed,
            lang=self._lang,
        )
        if len(samples) == 0:
            return
        pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16)
        frame = rtc.AudioFrame(
            data=pcm.tobytes(),
            sample_rate=sample_rate,
            num_channels=1,
            samples_per_channel=len(pcm),
        )
        self._event_ch.send_nowait(
            tts.SynthesizedAudio(
                frame=frame,
                request_id=str(uuid.uuid4()),
                is_final=True,
                delta_text=text,
            )
        )


class LocalKokoroTTS(tts.TTS):
    """Optional higher-memory Kokoro ONNX TTS engine."""

    def __init__(
        self,
        *,
        model_path: str | None = None,
        voices_path: str | None = None,
        voice: str | None = None,
        speed: float = 1.0,
        lang: str = "en-us",
    ) -> None:
        from kokoro_onnx import Kokoro

        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=24000,
            num_channels=1,
        )
        resolved_model = model_path or os.getenv("KOKORO_MODEL_PATH") or str(DEFAULT_KOKORO_MODEL)
        resolved_voices = voices_path or os.getenv("KOKORO_VOICES_PATH") or str(DEFAULT_KOKORO_VOICES)
        self._voice = voice or os.getenv("KOKORO_VOICE", "af_heart")
        self._speed = speed
        self._lang = lang
        logger.info("Loading Kokoro ONNX TTS (%s)...", resolved_model)
        self._kokoro = Kokoro(resolved_model, resolved_voices)

    def warm_up(self) -> None:
        self._kokoro.create("Ready.", voice=self._voice, speed=self._speed, lang=self._lang)

    def synthesize(
        self,
        text: str,
        *,
        conn_options: Optional[APIConnectOptions] = None,
    ) -> tts.ChunkedStream:
        return _KokoroChunkedStream(
            tts_instance=self,
            input_text=text,
            conn_options=conn_options,
        )


class TelemetryBus:
    """Publishes structured real-time events over LiveKit room data channel."""

    def __init__(self, room: rtc.Room, loop: asyncio.AbstractEventLoop) -> None:
        self._room = room
        self._loop = loop

    def send(self, event_type: str, payload: dict[str, Any], *, reliable: bool = True) -> None:
        message = json.dumps({"type": event_type, "data": payload}).encode("utf-8")

        async def _publish() -> None:
            try:
                if self._room.isconnected():
                    await self._room.local_participant.publish_data(
                        message,
                        reliable=reliable,
                        topic="telemetry",
                    )
            except Exception as exc:
                logger.debug("Telemetry publish skipped (%s): %s", event_type, exc)

        if self._loop.is_running():
            self._loop.call_soon_threadsafe(
                lambda: asyncio.create_task(_publish())
            )
