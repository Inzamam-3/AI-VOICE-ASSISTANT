"""Conversational vehicle helper with a conservative, always-available fallback."""
from __future__ import annotations

import json
import logging
import os
import re
import uuid
from pathlib import Path

import httpx

logger = logging.getLogger("torque.voice")
KB_PATH = Path(__file__).resolve().parents[1] / "data" / "vehicle_kb.json"
KB = json.loads(KB_PATH.read_text(encoding="utf-8"))
GREETING = "Hi! I’m your Torque Studio vehicle assistant. What is the make and model of your car, and what problem are you experiencing today?"


def find_issue(text: str) -> str | None:
    normalized = text.casefold().replace("’", "'")
    for name, item in KB["issues"].items():
        if any(term in normalized for term in item["terms"]):
            return name
    return None


def find_car_model(text: str) -> str:
    match = re.search(
        r"\b(honda|hyundai|toyota|ford|kia|mazda|nissan|volkswagen|vw|bmw|audi|chevrolet|tata|maruti|suzuki|mahindra|skoda)\s+([a-z0-9-]+)",
        text, re.IGNORECASE,
    )
    return f"{match.group(1).title()} {match.group(2).title()}" if match else ""


class ConversationStore:
    """Per-process, per-session state. Sessions are small and contain no secrets."""

    def __init__(self) -> None:
        self.sessions: dict[str, dict] = {}

    def start(self) -> dict:
        if len(self.sessions) >= 500:
            self.sessions.pop(next(iter(self.sessions)))
        session_id = uuid.uuid4().hex
        self.sessions[session_id] = {
            "car_model": "", "primary_issue": "", "answers_collected": [],
            "questions_asked": 0, "stage": "gathering_details",
        }
        return {"session_id": session_id, "message": GREETING, "stage": "greeting"}

    async def reply(self, session_id: str, message: str) -> dict:
        state = self.sessions.get(session_id)
        if state is None:
            started = self.start()
            session_id = started["session_id"]
            state = self.sessions[session_id]
        text = message.strip()[:500]
        if not text:
            return {"session_id": session_id, "message": "Tell me a little more about what you’re noticing.", "stage": state["stage"]}
        state["car_model"] = find_car_model(text) or state["car_model"]
        state["primary_issue"] = find_issue(text) or state["primary_issue"]

        if state["stage"] == "follow_up":
            if any(word in text.casefold() for word in ("slot", "schedule", "appointment")):
                state["stage"] = "gathering_details"
                return {"session_id": session_id, "message": "I can check service times. Would you like tomorrow’s openings?", "stage": state["stage"]}
            state.update({"car_model": "", "primary_issue": "", "answers_collected": [], "questions_asked": 0, "stage": "gathering_details"})
            state["car_model"] = find_car_model(text)
            state["primary_issue"] = find_issue(text) or ""

        if not state["primary_issue"]:
            state["stage"] = "gathering_details"
            return {"session_id": session_id, "message": "What problem are you noticing, and when does it happen?", "stage": state["stage"]}
        if not state["car_model"]:
            state["stage"] = "gathering_details"
            return {"session_id": session_id, "message": "What make and model is the car?", "stage": state["stage"]}

        issue = KB["issues"][state["primary_issue"]]
        if state["questions_asked"] > len(state["answers_collected"]):
            state["answers_collected"].append(text)
        if state["questions_asked"] < len(issue["questions"]):
            question = issue["questions"][state["questions_asked"]]
            state["questions_asked"] += 1
            state["stage"] = "gathering_details"
            return {"session_id": session_id, "message": question, "stage": state["stage"]}

        state["stage"] = "diagnosis_and_advice"
        solution = {
            "car_model": state["car_model"],
            "likely_cause": issue["cause"],
            "safety": issue["safety"],
            "tools_needed": issue["tools"],
            "tag": issue["tag"],
            "checklist": issue["checklist"],
            "issue": state["primary_issue"],
        }
        message_out = (f"For your {state['car_model']}, {issue['cause']} "
                       f"Safety first: {issue['safety']} Next, {'; '.join(issue['checklist'])}. "
                       "Would you like to check anything else or see open service slots?")
        message_out = await optional_llm_polish(message_out, state)
        state["stage"] = "follow_up"
        return {"session_id": session_id, "message": message_out, "solution": solution,
                "stage": state["stage"], "state": public_state(state)}


def public_state(state: dict) -> dict:
    return {key: state[key] for key in ("car_model", "primary_issue", "answers_collected", "stage")}


async def optional_llm_polish(rule_answer: str, state: dict) -> str:
    """Optionally shorten the grounded answer; any provider issue uses local rules."""
    provider = os.getenv("LLM_PROVIDER", "openai").strip().casefold()
    api_key = os.getenv("GEMINI_API_KEY" if provider == "gemini" else "OPENAI_API_KEY", "").strip()
    if not api_key:
        return rule_answer
    system = ("You are a calm vehicle service assistant. Keep advice short and spoken-friendly. "
              "Preserve the supplied safety warning and checklist. Never claim certainty.")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8, connect=3)) as client:
            if provider == "gemini":
                model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                response = await client.post(url, params={"key": api_key}, json={
                    "system_instruction": {"parts": [{"text": system}]},
                    "contents": [{"parts": [{"text": rule_answer}]}],
                    "generationConfig": {"maxOutputTokens": 220},
                })
                response.raise_for_status()
                return response.json()["candidates"][0]["content"]["parts"][0]["text"].strip() or rule_answer
            if provider != "openai":
                return rule_answer
            response = await client.post("https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"}, json={
                    "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": rule_answer}],
                    "max_tokens": 220, "temperature": 0.2,
                })
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"].strip() or rule_answer
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, AttributeError) as error:
        logger.info("Optional language provider fallback (%s)", type(error).__name__)
        return rule_answer
