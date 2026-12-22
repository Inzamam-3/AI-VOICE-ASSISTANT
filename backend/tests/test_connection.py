import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import aiohttp
from livekit import api

import connection


class ProviderTests(unittest.TestCase):
    def test_provider_statuses_and_payload(self):
        config = connection.ProviderConfig("https://example.test/v1", "test-model", "test-key")
        for status in (200, 400, 401, 403, 429, 500):
            def respond(request):
                self.assertEqual(request.url.path, "/v1/chat/completions")
                self.assertEqual(request.headers["authorization"], "Bearer test-key")
                self.assertEqual(json.loads(request.content)["model"], "test-model")
                return httpx.Response(status, json={"choices": [{"message": {"content": '{"ok":true}'}}]})
            transport = httpx.MockTransport(respond)
            if status == 200:
                connection.test_provider(config, transport)
            else:
                with self.assertRaises(connection.ConnectionErrorInfo) as caught:
                    connection.test_provider(config, transport)
                self.assertEqual(caught.exception.status, status if status != 500 else 502)

    def test_unreachable_and_incompatible(self):
        config = connection.ProviderConfig("http://localhost/v1", "model")
        def timeout(request):
            raise httpx.ReadTimeout("timeout", request=request)
        for transport, expected in [(httpx.MockTransport(timeout), 504),
                                    (httpx.MockTransport(lambda _: httpx.Response(200, json={})), 502)]:
            with self.assertRaises(connection.ConnectionErrorInfo) as caught:
                connection.test_provider(config, transport)
            self.assertEqual(caught.exception.status, expected)

    def test_config_validation_and_masking(self):
        current = connection.ProviderConfig("http://localhost/v1", "model", "private")
        with self.assertRaises(connection.ConnectionErrorInfo):
            connection.candidate({"base_url": "not a URL"}, current)
        self.assertEqual(connection.candidate({}, current).api_key, "private")
        self.assertEqual(connection.candidate({"base_url": "https://example.test/v1"}, current).api_key, "")
        self.assertNotIn("private", json.dumps(current.public()))
        with tempfile.TemporaryDirectory() as directory, patch.object(connection, "CONFIG_PATH", Path(directory) / "config.json"):
            connection.save_config(current)
            self.assertEqual(connection.load_config(), current)


class RouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.env = patch.dict(os.environ, {"VOICE_DB_PATH": str(Path(cls.tmp.name) / "test.sqlite"),
                                          "VOICE_DATA_MODE": "demo"})
        cls.env.start()
        import server
        cls.server = server
        cls.client = server.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.tmp.cleanup()

    def test_provider_routes_return_structured_status(self):
        with patch.object(self.server, "test_provider"):
            self.assertEqual(self.client.post("/connection/test", json={}).status_code, 200)
            for body in ("not-json", "null", "[]", '"text"'):
                response = self.client.post("/connection/test", data=body, content_type="application/json")
                self.assertEqual(response.status_code, 400)
                self.assertFalse(response.json["ok"])
        for status in (400, 401, 403, 429):
            with patch.object(self.server, "test_provider", side_effect=connection.ConnectionErrorInfo(status, "Please check settings.")):
                response = self.client.post("/connection/test", json={})
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json["code"], status)
                self.assertFalse(response.json["ok"])

    def test_session_check_maps_provider_errors(self):
        for status in (401, 403, 429):
            error = api.TwirpError("test", "private detail", status=status)
            with patch.object(self.server, "check_voice_service", new=AsyncMock(side_effect=error)):
                response = self.client.post("/session/check")
                self.assertEqual(response.status_code, status)
                self.assertNotIn("private detail", response.get_data(as_text=True))
        with patch.object(self.server, "check_voice_service", new=AsyncMock(return_value=None)):
            self.assertEqual(self.client.post("/session/check").status_code, 200)
        error = aiohttp.ContentTypeError(request_info=None, history=(), status=401)
        with patch.object(self.server, "check_voice_service", new=AsyncMock(side_effect=error)):
            self.assertEqual(self.client.post("/session/check").status_code, 401)

    def test_unexpected_errors_are_structured(self):
        with patch.object(self.server, "test_provider", side_effect=RuntimeError("unexpected")):
            with self.assertLogs(self.server.app.logger, level="ERROR"):
                response = self.client.post("/connection/test", json={})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json["code"], 500)
        self.assertNotIn("unexpected", response.get_data(as_text=True))

    def test_client_payload_has_no_source_metadata(self):
        response = self.client.get("/context")
        self.assertEqual(response.status_code, 200)
        data = response.get_data(as_text=True).lower()
        for value in ("youtube", "youtu.be", "chapter", "video", "timestamp", "54:34", "26:23"):
            self.assertNotIn(value, data)
        self.assertIn("schedule", response.json)
        self.assertIn("deliveries", response.json)


if __name__ == "__main__":
    unittest.main()
