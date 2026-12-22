"""Exercise the connection route against a local compatible HTTP provider."""
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch


class ProviderHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        valid = (self.path == "/v1/chat/completions"
                 and self.headers.get("Authorization") == "Bearer valid-key"
                 and body.get("model") == "test-model")
        payload = json.dumps(
            {"choices": [{"message": {"content": '{"ok":true}'}}]} if valid else {"error": "invalid key"}
        ).encode()
        self.send_response(200 if valid else 401)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format, *args):
        pass


class ProviderHttpTests(unittest.TestCase):
    def test_real_http_success_and_invalid_key(self):
        provider = ThreadingHTTPServer(("127.0.0.1", 0), ProviderHandler)
        thread = threading.Thread(target=provider.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
                "VOICE_DB_PATH": str(Path(directory) / "test.sqlite"), "VOICE_DATA_MODE": "live"
            }):
                import connection
                from server import app
                with patch.object(connection, "CONFIG_PATH", Path(directory) / "settings.json"):
                    client = app.test_client()
                    config = {"base_url": f"http://127.0.0.1:{provider.server_port}/v1",
                              "model": "test-model", "api_key": "valid-key"}
                    self.assertEqual(client.post("/connection/test", json=config).status_code, 200)
                    response = client.post("/connection/test", json={**config, "api_key": "invalid-key"})
                    self.assertEqual(response.status_code, 401)
                    self.assertFalse(response.json["ok"])
                    self.assertNotIn("invalid-key", response.get_data(as_text=True))
        finally:
            provider.shutdown()
            provider.server_close()
            thread.join(timeout=2)
