import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from diagnostics import SOLUTIONS, match_solution


class DiagnosticTests(unittest.TestCase):
    def test_matches_safety_and_starting_without_guessing(self):
        self.assertEqual(match_solution("My car won’t start").id, "starting")
        self.assertEqual(match_solution("It cranks but won't start").id, "crank-no-start")
        self.assertEqual(match_solution("My brake pedal feels soft").urgency, "stop")
        self.assertEqual(match_solution("The engine is overheating").id, "overheat")
        self.assertIsNone(match_solution("What does a brake service cost?"))
        self.assertIsNone(match_solution("Something seems wrong"))
        for item in SOLUTIONS:
            self.assertTrue(item.causes and item.safety and item.diy and item.mechanic and item.checklist)

    def test_routes_return_cards_and_clarify(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "VOICE_DB_PATH": str(Path(directory) / "test.sqlite"), "VOICE_DATA_MODE": "live"
        }):
            from server import app
            client = app.test_client()
            self.assertEqual(client.get("/diagnostics/presets").status_code, 200)
            response = client.post("/diagnostics/assess", json={"symptoms": "brakes feel soft"})
            self.assertEqual(response.json["solution"]["id"], "brakes")
            unknown = client.post("/diagnostics/assess", json={"symptoms": "something is wrong"})
            self.assertIsNone(unknown.json["solution"])
            self.assertTrue(unknown.json["message"])
            self.assertEqual(client.post("/diagnostics/assess", json={"preset_id": "missing"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
