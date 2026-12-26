"""Quick local check of the diagnostic path and sample operations data."""
from __future__ import annotations

import asyncio
import time

try:
    from .tools_data import operations
    from .voice_agent import ConversationStore
except ImportError:
    from tools_data import operations
    from voice_agent import ConversationStore


async def evaluate() -> tuple[bool, float]:
    started = time.perf_counter()
    store = ConversationStore()
    session = store.start()
    identifier = session["session_id"]
    await store.reply(identifier, "Honda City, my car won’t start")
    await store.reply(identifier, "The dashboard is dim and I hear a click")
    result = await store.reply(identifier, "It stays silent")
    records = operations()
    okay = bool(result.get("custom_solution", {}).get("checklist")) and bool(records["schedule"])
    return okay, (time.perf_counter() - started) * 1000


def main() -> int:
    okay, milliseconds = asyncio.run(evaluate())
    print(f"conversation={'pass' if okay else 'fail'} sample_data={'pass' if okay else 'fail'} elapsed_ms={milliseconds:.1f}")
    return 0 if okay else 1


if __name__ == "__main__":
    raise SystemExit(main())
