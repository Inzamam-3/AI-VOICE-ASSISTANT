import unittest

from local_plugins import evaluate_transcript
from voice_agent import display_text


class SpeechTests(unittest.TestCase):
    def test_display_removes_media_references_but_keeps_clock_times(self):
        text = display_text("video chapter at 12:34 https://example.test/clip, slot at 09:30 AM")
        for term in ("video", "chapter", "12:34", "https://"):
            self.assertNotIn(term, text.lower())
        self.assertIn("09:30 AM", text)

    def test_silence_and_repetition_rejected(self):
        params = dict(avg_logprob=-0.2, no_speech_prob=0.1, compression_ratio=1.1,
                      rms=0.02, audio_duration=2.0)
        self.assertFalse(evaluate_transcript(text="thanks for watching.", **params)[0])
        self.assertFalse(evaluate_transcript(text="hello hello hello hello", **params)[0])
        self.assertFalse(evaluate_transcript(text="track order", **{**params, "rms": 0.001})[0])
        self.assertFalse(evaluate_transcript(text="track order", **{**params, "avg_logprob": -1.2})[0])
        self.assertTrue(evaluate_transcript(text="track order", **params)[0])


if __name__ == "__main__":
    unittest.main()
