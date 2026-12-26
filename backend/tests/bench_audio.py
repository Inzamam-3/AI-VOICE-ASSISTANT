"""Offline synthetic speech benchmark. No microphone or external service required."""
from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

import numpy as np
from livekit import rtc
from piper_tts import PiperVoice

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from local_plugins import LocalFasterWhisperSTT
from speech_policy import AUTOMOTIVE_HOTWORDS, profile_hints

PHRASES = (
    ("The alternator warning light is on.", ("alternator", "warning")),
    ("The brake rotor is making a noise.", ("brake", "rotor")),
    ("The engine has a misfire.", ("engine", "misfire")),
)


def to_frame(pcm: np.ndarray) -> rtc.AudioFrame:
    samples = (np.clip(pcm, -1, 0.9999) * 32768).astype(np.int16)
    return rtc.AudioFrame(data=samples.tobytes(), sample_rate=16000,
                          num_channels=1, samples_per_channel=len(samples))


def make_audio(voice: PiperVoice, text: str) -> np.ndarray:
    chunks = list(voice.synthesize(text))
    rate = chunks[0].sample_rate
    pcm = np.concatenate([np.frombuffer(c.audio_int16_bytes, dtype=np.int16) for c in chunks]).astype(np.float32) / 32768
    return np.interp(np.arange(int(len(pcm) * 16000 / rate)) * rate / 16000,
                     np.arange(len(pcm)), pcm).astype(np.float32)


def add_noise(pcm: np.ndarray) -> np.ndarray:
    rng = np.random.default_rng(42)
    noise = rng.normal(0, 1, len(pcm))
    noise += 0.3 * np.sin(2 * np.pi * 60 * np.arange(len(pcm)) / 16000)
    noise *= np.sqrt(np.mean(pcm ** 2)) / max(np.sqrt(np.mean(noise ** 2)), 1e-9) / (10 ** (12 / 20))
    return np.clip(pcm + noise, -1, 0.9999).astype(np.float32)


async def run(strict: bool) -> int:
    cache = ROOT / "models" / "whisper"
    if not any(cache.glob("models--*faster-whisper-base.en*/snapshots/*/model.bin")):
        raise SystemExit("The local base.en model is missing. Run setup.ps1 first.")
    voice = PiperVoice.load(str(ROOT / "models/piper/en_US-lessac-medium.onnx"))
    stt = LocalFasterWhisperSTT(model_size="base.en", download_root=str(cache))
    stt.warm_up()
    failed = False
    for phrase, keywords in PHRASES:
        pcm = make_audio(voice, phrase)
        for label, sample in (("clean", pcm), ("12 dB noise", add_noise(pcm))):
            started = time.perf_counter()
            result = await stt.transcribe_buffer(to_frame(sample), "en", profile_hints("en-US", AUTOMOTIVE_HOTWORDS))
            elapsed = (time.perf_counter() - started) * 1000
            found = all(keyword in result["text"].lower() for keyword in keywords)
            decision = result["decision"]
            print(f"{label:12} {elapsed:6.0f} ms  {decision:7} score={result['confidence']:.2f} "
                  f"keyword={'yes' if found else 'no'}  {result['text']}")
            failed |= decision == "accept" and not found
    if strict and failed:
        print("A known keyword was missed in an automatically accepted transcript.")
        return 1
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--strict", action="store_true", help="Fail on an accepted transcript missing its keyword")
    raise SystemExit(asyncio.run(run(parser.parse_args().strict)))
