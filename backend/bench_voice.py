"""Local synthetic speech smoke test. Requires the installed voice models."""
import asyncio
import time

import numpy as np
from livekit.plugins import silero

from local_plugins import LocalFasterWhisperSTT, LocalPiperTTS


async def main():
    start = time.perf_counter()
    silero.VAD.load()
    voice = LocalPiperTTS()
    whisper = LocalFasterWhisperSTT()
    print(f"Model initialization: {(time.perf_counter() - start):.2f}s")
    start = time.perf_counter()
    chunks = []
    rate = 0
    async for event in voice.synthesize("What slots are open tomorrow?"):
        frame = event.frame
        rate = frame.sample_rate
        chunks.append(np.frombuffer(frame.data, dtype=np.int16).copy())
    if not chunks or not rate:
        raise RuntimeError("Speech synthesis produced no audio.")
    audio = np.concatenate(chunks).astype(np.float32) / 32768.0
    tts_ms = (time.perf_counter() - start) * 1000
    audio = np.interp(np.arange(int(len(audio) * 16000 / rate)) * rate / 16000,
                      np.arange(len(audio)), audio).astype(np.float32)
    result = await asyncio.to_thread(whisper._transcribe_sync, audio, "en")
    print(f"Speech synthesis: {tts_ms:.0f}ms")
    print(f"Recognition: {result['stt_ms']:.0f}ms, accepted={result['accepted']}, "
          f"confidence={result['confidence']:.2f}")
    print(f"Transcript: {result['text']}")


if __name__ == "__main__":
    asyncio.run(main())
