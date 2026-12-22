"""LiveKit response stream with a constrained, optional local intent classifier."""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable

import httpx
from livekit.agents import APIConnectOptions, llm

from grounding import GroundedOperations, Intent, detect_intent
from connection import ProviderConfig, headers, load_config

logger = logging.getLogger(__name__)
_INTENTS = ("time", "schedule", "delivery", "services", "tutorial", "vehicle", "unknown")


class IntentClassifier:
    """Only the intent is model-produced. IDs, dates and facts never come from it."""

    def __init__(self, client: httpx.AsyncClient, config: ProviderConfig | None = None) -> None:
        self.client = client
        self.config = config or load_config()

    async def classify(self, text: str) -> Intent:
        payload = {
            "model": self.config.model, "stream": True,
            "messages": [
                {"role": "system", "content": "Classify the request. Return JSON with one intent field, one of time, schedule, delivery, services, tutorial, vehicle, unknown. Use unknown if unclear."},
                {"role": "user", "content": text[:500]},
            ],
        }
        try:
            parts: list[str] = []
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
            intent = json.loads("".join(parts)).get("intent")
            if intent in _INTENTS:
                return intent  # type: ignore[return-value]
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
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
        self._event_ch.send_nowait(llm.ChatChunk(
            request_id=str(time.time_ns()),
            choices=[llm.Choice(delta=llm.ChoiceDelta(role="assistant", content=answer))],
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
