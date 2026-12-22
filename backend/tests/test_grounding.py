import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from db_driver import DatabaseDriver
from grounding import GroundedOperations, requested_date


class GroundingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        with patch.dict(os.environ, {"VOICE_DATA_MODE": "demo"}):
            self.db = DatabaseDriver(Path(self.tmp.name) / "test.sqlite")
        self.ops = GroundedOperations(self.db)
        self.now = datetime.now().astimezone()

    def tearDown(self):
        self.tmp.cleanup()

    def test_delivery_requires_matching_record(self):
        answer = self.ops.answer("Track order ORD-1001", now=self.now)
        self.assertIn("ORD-1001", answer.text)
        self.assertIn("demo", answer.text)
        self.assertIn("record", answer.text)
        missing = self.ops.answer("Track order ORD-9999", now=self.now)
        self.assertIn("couldn’t find", missing.text)
        self.assertNotIn("ETA", missing.text)

    def test_ambiguous_and_invalid_dates_do_not_guess(self):
        with self.assertRaises(ValueError):
            requested_date("next week", self.now)
        self.assertIn("Which date", self.ops.answer("slots on 2026-99-99", now=self.now).text)
        self.assertIn("appointment ID", self.ops.answer("when is my appointment", now=self.now).text)

    def test_change_requires_confirmation(self):
        before = len(self.db.list_appointments())
        result = self.ops.answer("Book an oil change tomorrow at 12:00 PM", now=self.now)
        self.assertIn("confirm", result.text)
        self.assertEqual(len(self.db.list_appointments()), before)
        self.ops.answer("confirm", now=self.now)
        self.assertEqual(len(self.db.list_appointments()), before + 1)
        self.ops.answer("confirm", now=self.now)
        self.assertEqual(len(self.db.list_appointments()), before + 1)

    def test_internal_explanation_has_no_attribution(self):
        text = self.ops.answer("Where is the frontend in the video?", now=self.now).text.lower()
        self.assertIn("react", text)
        for item in ("youtube", "video", "timestamp", "54:34", "http"):
            self.assertNotIn(item, text)

    def test_live_mode_does_not_seed(self):
        with patch.dict(os.environ, {"VOICE_DATA_MODE": "live"}):
            db = DatabaseDriver(Path(self.tmp.name) / "live.sqlite")
        self.assertEqual(db.list_deliveries(), [])
        self.assertEqual(db.list_services(), [])
        day = self.now.date().isoformat()
        self.assertEqual(db.get_open_slots(day), [])
        with db._get_connection() as conn:
            conn.execute("INSERT INTO slot_inventory VALUES (?, ?, ?, ?, ?)",
                         (day, "11:15 AM", "Bay A", 60, 1))
            conn.execute("INSERT INTO services VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         ("S1", "Inspection", "General", 45, 20, "Bay A", "Inspection", "now"))
            conn.commit()
        self.assertEqual(db.get_open_slots(day), ["11:15 AM"])
        db.book_appointment(service_name="Inspection", slot_date=day, slot_time="11:15 AM")
        self.assertEqual(db.get_open_slots(day), [])
        with self.assertRaises(ValueError):
            db.book_appointment(service_name="Inspection", slot_date=day, slot_time="11:15 AM")


if __name__ == "__main__":
    unittest.main()
