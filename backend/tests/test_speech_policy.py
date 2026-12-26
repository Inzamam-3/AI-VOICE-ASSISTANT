import asyncio
import unittest

import numpy as np
from livekit import rtc

from grounded_llm import sentence_stream, sentences
from local_plugins import _resample_to_16k_mono
from speech_policy import speech_decision


class SpeechPolicyTests(unittest.TestCase):
    def test_only_clear_speech_is_automatic(self):
        sample = {"text": "The alternator light is on", "accepted": True, "reason": "ok"}
        self.assertEqual(speech_decision({**sample, "confidence": 0.84}, 0.72), "accept")
        self.assertEqual(speech_decision({**sample, "confidence": 0.62}, 0.72), "confirm")
        self.assertEqual(speech_decision({**sample, "confidence": 0.38, "accepted": False,
                                          "reason": "low_confidence"}, 0.72), "confirm")
        for reason in ("high_no_speech_prob", "repetitive_hallucination", "low_audio_energy"):
            self.assertEqual(speech_decision({**sample, "confidence": 0.9, "accepted": False,
                                              "reason": reason}), "repeat")
        self.assertEqual(speech_decision({**sample, "confidence": float("nan")}), "repeat")
        self.assertEqual(speech_decision({**sample, "text": "...", "confidence": 0.9}), "repeat")

    def test_stereo_and_sample_rate_are_normalized(self):
        stereo = np.tile(np.array([8000, 4000], dtype=np.int16), 4800)
        frame = rtc.AudioFrame(data=stereo.tobytes(), sample_rate=48000, num_channels=2,
                               samples_per_channel=4800)
        mono = _resample_to_16k_mono(frame)
        self.assertLessEqual(abs(len(mono) - 1600), 2)
        self.assertAlmostEqual(float(np.mean(mono[100:-100])), 6000 / 32768, places=3)

    def test_sentences_stream_in_order(self):
        text = "Stop safely. Arrange an inspection."
        self.assertEqual(sentences(text), ["Stop safely.", "Arrange an inspection."])
        async def collect():
            return [part async for part in sentence_stream(text)]
        self.assertEqual("".join(asyncio.run(collect())).strip(), text)


if __name__ == "__main__":
    unittest.main()
