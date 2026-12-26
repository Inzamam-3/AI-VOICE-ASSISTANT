"""Test the running app through its browser-facing API using synthetic speech."""
import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

from e2e_local import run_room

parser = argparse.ArgumentParser()
parser.add_argument("--base-url", default="http://127.0.0.1:8000")
args = parser.parse_args()
base = args.base_url.rstrip("/")
opener = build_opener(ProxyHandler({}))


def request(path: str, post: bool = False):
    req = Request(base + path, data=b"{}" if post else None,
                  headers={"Content-Type": "application/json"} if post else {})
    with opener.open(req, timeout=40) as response:
        return json.load(response)


assert request("/session/check", True)["ok"]
assert request("/connection/test", True)["ok"]
session = request("/getToken")
with tempfile.TemporaryDirectory() as temporary:
    audio = Path(temporary) / "speech.pcm"
    subprocess.run([sys.executable, str(Path(__file__).with_name("e2e_local.py")),
                    "--audio", str(audio), "--diagnostic"], check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    asyncio.run(run_room(session["url"], "", "", audio, diagnostic=True, token=session["token"]))
