"""Allocate local application ports without disrupting other running services."""
from __future__ import annotations

import json
import os
import socket
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent


def available(preferred: int, kind: int, used: set[tuple[int, int]]) -> int:
    for candidate in [preferred, *([0] * 20)]:
        if (kind, candidate) in used:
            continue
        try:
            with socket.socket(socket.AF_INET, kind) as sock:
                sock.bind(("127.0.0.1", candidate))
                port = sock.getsockname()[1]
            if (kind, port) not in used:
                used.add((kind, port))
                return port
        except OSError:
            continue
    raise OSError("Could not allocate a local application port.")


def media_port(kind: int, used: set[tuple[int, int]]) -> int:
    """Check the wildcard interfaces used by the media server, including IPv6."""
    for _ in range(20):
        try:
            with socket.socket(socket.AF_INET6, kind) as sock:
                sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
                sock.bind(("::", 0))
                port = sock.getsockname()[1]
        except OSError:
            with socket.socket(socket.AF_INET, kind) as sock:
                sock.bind(("0.0.0.0", 0))
                port = sock.getsockname()[1]
        if (kind, port) not in used:
            used.add((kind, port))
            return port
    raise OSError("Could not allocate a media port.")


def main() -> None:
    load_dotenv(ROOT / ".env")
    used: set[tuple[int, int]] = set()
    api_port = available(int(os.getenv("API_PORT", "8000")), socket.SOCK_STREAM, used)
    web_port = available(int(os.getenv("VOICE_WEB_PORT", "5500")), socket.SOCK_STREAM, used)
    url = os.getenv("LIVEKIT_URL", "ws://127.0.0.1:7880")
    parsed = urlsplit(url)
    config_path = ""
    from connection import load_config
    provider = urlsplit(load_config().base_url)
    ollama_needed = False
    if provider.hostname in ("127.0.0.1", "localhost") and provider.port == 11434:
        try:
            with socket.create_connection((provider.hostname, 11434), timeout=1):
                pass
        except OSError:
            ollama_needed = True
    if parsed.scheme == "ws" and parsed.hostname in ("127.0.0.1", "localhost"):
        key, secret = os.getenv("LIVEKIT_API_KEY"), os.getenv("LIVEKIT_API_SECRET")
        if not key or not secret:
            raise ValueError("Set LiveKit credentials in backend/.env.")
        port = available(parsed.port or 7880, socket.SOCK_STREAM, used)
        tcp = media_port(socket.SOCK_STREAM, used)
        udp = media_port(socket.SOCK_DGRAM, used)
        url = f"ws://127.0.0.1:{port}"
        directory = ROOT / ".runtime"
        directory.mkdir(exist_ok=True)
        config = directory / f"launch-{uuid.uuid4().hex}.yaml"
        config.write_text(
            f"port: {port}\nrtc:\n  node_ip: 127.0.0.1\n  use_external_ip: false\n"
            f"  tcp_port: {tcp}\n  udp_port: {udp}\nkeys:\n  {json.dumps(key)}: {json.dumps(secret)}\n",
            encoding="utf-8",
        )
        config_path = str(config)
    print(json.dumps({"api_port": api_port, "web_port": web_port, "livekit_url": url,
                      "livekit_config": config_path, "ollama_needed": ollama_needed,
                      "warm_worker": int(os.getenv("VOICE_IDLE_PROCESSES", "1")) > 0}))


if __name__ == "__main__":
    main()
