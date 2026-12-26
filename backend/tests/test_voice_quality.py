import asyncio
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from diagnostics import SOLUTIONS
from speech_policy import AUTOMOTIVE_HOTWORDS, SPEECH_PROFILES, profile_hints, speech_decision
from turn_tasks import TurnTasks


class VoiceQualityTests(unittest.IsolatedAsyncioTestCase):
    def test_regional_hints_preserve_automotive_terms(self):
        self.assertEqual(set(SPEECH_PROFILES), {"en-US", "en-GB", "en-IN", "en-AU"})
        self.assertIn("tyre", profile_hints("en-GB", AUTOMOTIVE_HOTWORDS))
        self.assertIn("alternator", profile_hints("en-IN", AUTOMOTIVE_HOTWORDS))
        self.assertEqual(profile_hints("unknown", "starter"), "starter")

    def test_uncertain_and_silent_input_never_auto_sends(self):
        base = {"text": "The brake rotor squeals", "accepted": True, "reason": "ok"}
        self.assertEqual(speech_decision({**base, "confidence": 0.9}), "accept")
        self.assertEqual(speech_decision({**base, "confidence": 0.55}), "confirm")
        self.assertEqual(speech_decision({**base, "text": "The alternator wiring light is on",
                                          "confidence": 0.95}), "confirm")
        self.assertEqual(speech_decision({**base, "confidence": 0.99, "accepted": False,
                                          "reason": "high_no_speech_prob"}), "repeat")

    def test_solution_payloads_have_no_media_attribution(self):
        for solution in SOLUTIONS:
            self.assertIsNone(re.search(r"timestamp|\b\d{1,2}:\d{2}:\d{2}\b",
                                        json.dumps(solution.public()), re.I))

    def test_workshop_and_operations_responses_have_no_media_attribution(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "VOICE_DB_PATH": str(Path(directory) / "records.sqlite"), "VOICE_DATA_MODE": "demo",
        }):
            from server import app
            client = app.test_client()
            responses = [client.get("/diagnostics/presets"), client.get("/context"),
                         client.post("/diagnostics/assess", json={"symptoms": "My car won’t start"})]
            for response in responses:
                self.assertEqual(response.status_code, 200)
                self.assertIsNone(re.search(r"timestamp|\b\d{1,2}:\d{2}:\d{2}\b",
                                            response.get_data(as_text=True), re.I))

    async def test_barge_in_stops_playback_and_cancels_stale_work(self):
        tasks = TurnTasks()
        started = asyncio.Event()
        cancelled = asyncio.Event()
        output = []

        async def pending():
            started.set()
            try:
                await asyncio.sleep(30)
                output.append("stale reply")
            finally:
                cancelled.set()

        tasks.schedule(pending())
        await started.wait()
        tasks.interrupt(lambda: output.append("playback stopped"))
        self.assertEqual(output, ["playback stopped"])
        await asyncio.wait_for(cancelled.wait(), 1)
        await tasks.close()
        self.assertEqual(output, ["playback stopped"])


if __name__ == "__main__":
    unittest.main()
