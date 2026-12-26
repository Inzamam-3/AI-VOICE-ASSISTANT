"""Small grounding and local latency check; no voice models are loaded."""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tools_data import assess, operations  # noqa: E402


def main() -> int:
    started = time.perf_counter()
    diagnostic = assess("My car won’t start")
    data = operations()
    missing = not diagnostic["solution"] or not data["schedule"] or "deliveries" not in data
    elapsed_ms = (time.perf_counter() - started) * 1000
    print(f"grounding={'fail' if missing else 'pass'} local_data={'fail' if missing else 'pass'} latency_ms={elapsed_ms:.1f}")
    return int(missing)


if __name__ == "__main__":
    raise SystemExit(main())
