"""LiveKit response stream with a constrained, optional local intent classifier."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from collections.abc import AsyncIterator, Callable

import httpx
from livekit.agents import APIConnectOptions, llm

from grounding import GroundedOperations, Intent, detect_intent
from connection import ProviderConfig, headers, load_config
from diagnostics import match_solution, voice_summary

logger = logging.getLogger(__name__)
_INTENTS = ("time", "schedule", "delivery", "services", "tutorial", "vehicle", "unknown")


def sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+(?=[A-Z])", text.strip()) if part.strip()]


async def sentence_stream(text: str) -> AsyncIterator[str]:
    for sentence in sentences(text):
        yield sentence + " "


class IntentClassifier:
    """Only the intent is model-produced. IDs, dates and facts never come from it."""

    def __init__(self, client: httpx.AsyncClient, config: ProviderConfig | None = None) -> None:
        self.client = client
        self.config = config or load_config()

    async def classify(self, text: str) -> Intent:
        payload = {
            "model": self.config.model, "stream": True, "max_tokens": 40,
            "messages": [
                {"role": "system", "content": "Classify the request. Return JSON with one intent field, one of time, schedule, delivery, services, tutorial, vehicle, unknown. Use unknown if unclear."},
                {"role": "user", "content": text[:500]},
            ],
        }
        try:
            parts: list[str] = []
            async with asyncio.timeout(0.7):
                async with self.client.stream("POST", f"{self.config.base_url.rstrip('/')}/chat/completions",
                                              headers=headers(self.config), json=payload) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        event = json.loads(data)
                        choices = event.get("choices", [])
                        if choices:
                            parts.append(choices[0].get("delta", {}).get("content") or "")
                            try:
                                intent = json.loads("".join(parts)).get("intent")
                                if intent in _INTENTS:
                                    return intent  # type: ignore[return-value]
                            except (ValueError, AttributeError):
                                pass
            intent = json.loads("".join(parts)).get("intent")
            if intent in _INTENTS:
                return intent  # type: ignore[return-value]
        except (TimeoutError, httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
            logger.info("Intent classification unavailable.")
        return "unknown"


class GroundedStream(llm.LLMStream):
    def __init__(self, owner: GroundedLLM, **kwargs) -> None:
        super().__init__(owner, **kwargs)
        self.owner = owner

    async def _run(self) -> None:
        message = next((m for m in reversed(self._chat_ctx.messages) if m.role == "user"), None)
        text = message.content if message and isinstance(message.content, str) else ""
        answer = await self.owner.resolve(text)
        self.owner.emit("tts_start", {})
        request_id = str(time.time_ns())
        async for sentence in sentence_stream(answer):
            self._event_ch.send_nowait(llm.ChatChunk(
                request_id=request_id,
                choices=[llm.Choice(delta=llm.ChoiceDelta(role="assistant", content=sentence))],
            ))


class GroundedLLM(llm.LLM):
    def __init__(self, operations: GroundedOperations, classifier: IntentClassifier,
                 emit: Callable[[str, dict], None]) -> None:
        super().__init__()
        self.operations = operations
        self.classifier = classifier
        self.emit = emit

    async def resolve(self, text: str) -> str:
        start = time.perf_counter()
        identifier = str(uuid.uuid4())
        self.emit("timing", {"stage": "llm", "state": "start", "id": identifier})
        try:
            return await self._resolve(text)
        finally:
            self.emit("timing", {"stage": "llm", "state": "end", "id": identifier,
                                 "duration_ms": (time.perf_counter() - start) * 1000})

    async def _resolve(self, text: str) -> str:
        start = time.perf_counter()
        solution = match_solution(text)
        if solution:
            self.emit("solution", solution.public())
            return voice_summary(solution)
        if (any(word in text.lower() for word in ("car", "vehicle")) and
                any(word in text.lower() for word in ("problem", "issue", "trouble", "help"))):
            return "What are the make, model, year and fuel type? Tell me the symptoms and any warning lights."
        intent = detect_intent(text)
        if intent == "unknown" and len(text.split()) >= 3:
            intent = await self.classifier.classify(text)
        try:
            answer = self.operations.answer(text, intent if intent != "unknown" else None)
        except (ValueError, OSError) as exc:
            logger.warning("Operational lookup failed: %s", exc)
            self.emit("error", {"message": "The local data source could not be read."})
            return "I couldn’t check the local records right now. Please try again."
        except Exception:
            logger.exception("Operational lookup failed")
            self.emit("error", {"message": "The local data source could not be read."})
            return "I couldn’t check the local records right now. Please try again."
        logger.debug("Response resolution took %.1f ms", (time.perf_counter() - start) * 1000)
        return answer.text

    def chat(self, *, chat_ctx: llm.ChatContext, conn_options: APIConnectOptions = APIConnectOptions(),
             fnc_ctx=None, **kwargs) -> GroundedStream:
        return GroundedStream(self, chat_ctx=chat_ctx, fnc_ctx=fnc_ctx, conn_options=conn_options)
