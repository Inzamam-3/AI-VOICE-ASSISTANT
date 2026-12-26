"""Track cancellable work associated with the current voice turn."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
from typing import Any

logger = logging.getLogger("voice-agent")


class TurnTasks:
    def __init__(self) -> None:
        self._tasks: set[asyncio.Task] = set()

    def schedule(self, work: Coroutine[Any, Any, Any]) -> None:
        task = asyncio.create_task(work)
        self._tasks.add(task)

        def finished(done: asyncio.Task) -> None:
            self._tasks.discard(done)
            if not done.cancelled() and done.exception():
                logger.error("Voice task failed", exc_info=done.exception())

        task.add_done_callback(finished)

    def cancel(self) -> None:
        for task in tuple(self._tasks):
            task.cancel()

    def interrupt(self, stop_playback: Callable[[], None]) -> None:
        self.cancel()
        stop_playback()

    async def close(self) -> None:
        tasks = tuple(self._tasks)
        self.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
