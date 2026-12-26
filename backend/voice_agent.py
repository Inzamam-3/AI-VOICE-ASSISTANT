"""Deterministic, per-session vehicle conversations with an optional LLM polish."""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import uuid
from pathlib import Path

import httpx

from .tools_data import issue_rules, operations

logger = logging.getLogger("torque.voice")
DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "vehicle_kb.json"
KB = json.loads(DATA_PATH.read_text(encoding="utf-8"))
GREETING = (
    "Hi! I’m your Torque Studio vehicle assistant. What is the make and model of your car, "
    "and what problem are you experiencing today?"
)

STAGES = {
    "ask_vehicle_and_issue", "ask_issue", "ask_vehicle", "followup_1",
    "followup_2", "diagnosis_complete",
}
RESET_RE = re.compile(r"\b(start over|new car|reset|different car)\b", re.I)
SCHEDULE_RE = re.compile(r"\b(slot|slots|appointment|book|schedule|tomorrow|delivery|eta)\b", re.I)
MODEL_RE = re.compile(
    r"\b(honda|hyundai|toyota|ford|kia|mazda|nissan|volkswagen|vw|bmw|audi|"
    r"chevrolet|tata|maruti|suzuki|mahindra|skoda)\s+([a-z0-9-]+)", re.I,
)
BRAND_RE = re.compile(
    r"\b(honda|hyundai|toyota|ford|kia|mazda|nissan|volkswagen|vw|bmw|audi|"
    r"chevrolet|tata|maruti|suzuki|mahindra|skoda)\b", re.I,
)

# Normalize common speech-recognition substitutions before consulting the KB.
HOMOPHONES = (
    (re.compile(r"\b(breaks?|breaking|braking|pedal)\b", re.I), "brakes"),
    (re.compile(r"\b(wont start|will not start|not starting|no start|cranking|crank|ignition|starter)\b", re.I), "no_start"),
    (re.compile(r"\b(batry|battry|dead battery|alternator)\b", re.I), "battery"),
    (re.compile(r"\b(overheat|overheating|hot|temperature|coolant|cool ant|coolent|radiator|steam)\b", re.I), "overheating"),
    (re.compile(r"\b(a/c|ac|aircon|air con|not cooling|warm air)\b", re.I), "ac"),
    (re.compile(r"\b(noise|sound|squeal|squealing|grinding|clicking|rattling|vibration|shaking)\b", re.I), "noise_vibration"),
    (re.compile(r"\b(tyres?|staring|steering|alignment|pulling|suspension)\b", re.I), "steering_suspension"),
    (re.compile(r"\b(gears?|clutch|transmission|slipping)\b", re.I), "transmission"),
)


def normalize_message(text: str) -> str:
    """Make spoken text predictable while retaining useful words and order."""
    value = text.casefold().replace("’", "'")
    value = re.sub(r"[.,?!;:]", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    for pattern, replacement in HOMOPHONES:
        value = pattern.sub(replacement, value)
    return re.sub(r"\s+", " ", value).strip()


def find_car_model(text: str) -> str | None:
    match = MODEL_RE.search(text)
    if match:
        brand, model = match.groups()
        return f"{brand.title()} {model.title()}"
    brand = BRAND_RE.search(text)
    return brand.group(1).title() if brand else None


def find_issue(text: str) -> str | None:
    """Return the first matching KB category, prioritizing specific symptoms."""
    normalized = normalize_message(text)
    rules = issue_rules()
    priority = (
        "brakes", "no_start", "battery", "overheating", "ac",
        "steering_suspension", "transmission", "noise_vibration",
    )
    words = set(normalized.split())
    for category in priority:
        if category in words:
            return category
        entry = rules.get(category, {})
        if any(re.search(rf"\b{re.escape(term.casefold())}\b", normalized) for term in entry.get("terms", [])):
            return category
    return None


def _new_state() -> dict:
    return {
        "car_model": None,
        "issue_category": None,
        "primary_issue_text": None,
        "stage": "ask_vehicle_and_issue",
        "followup_index": 0,
        "answers": [],
        "asked_questions": [],
        "history": [],
        "last_reply": "",
        "custom_solution": None,
    }


def _public_state(state: dict) -> dict:
    return {key: value for key, value in state.items() if key != "history"}


class ConversationStore:
    """Small in-memory session store; the lock protects state transitions across requests."""

    def __init__(self) -> None:
        self.sessions: dict[str, dict] = {}
        self._lock = threading.RLock()

    def start(self) -> dict:
        with self._lock:
            if len(self.sessions) >= 500:
                self.sessions.pop(next(iter(self.sessions)))
            session_id = uuid.uuid4().hex
            state = _new_state()
            state["stage"] = "ask_vehicle_and_issue"
            self.sessions[session_id] = state
            state["last_reply"] = GREETING
            state["history"].append({"role": "assistant", "content": GREETING})
            return self._response(session_id, state, GREETING)

    def _response(self, session_id: str, state: dict, message: str, **extra) -> dict:
        return {
            "session_id": session_id,
            "message": message,
            "stage": state["stage"],
            "car_model": state["car_model"],
            "issue_category": state["issue_category"],
            "custom_solution": state["custom_solution"],
            "state": _public_state(state),
            **extra,
        }

    def _reset(self, state: dict) -> None:
        state.clear()
        state.update(_new_state())

    def _followup(self, state: dict, index: int) -> str:
        issue = issue_rules().get(state["issue_category"], issue_rules()["general"])
        questions = issue["questions"]
        index = min(index, len(questions) - 1)
        state["followup_index"] = index + 1
        state["stage"] = "followup_1" if index == 0 else "followup_2"
        question = questions[index]
        if question not in state["asked_questions"]:
            state["asked_questions"].append(question)
        return question

    def _diagnosis(self, state: dict) -> tuple[str, dict]:
        issue = issue_rules().get(state["issue_category"], issue_rules()["general"])
        answer_context = " ".join(state["answers"]).casefold()
        cause = issue["cause"]
        if state["issue_category"] == "brakes" and any(word in answer_context for word in ("sink", "floor", "warning", "light")):
            cause = "A brake hydraulic fault or low fluid is possible, especially with the pedal sinking or a warning light. An in-person brake inspection is needed."
        model = state["car_model"] or "your vehicle"
        solution = {
            "title": f"{model} · {issue['label']}",
            "car_model": state["car_model"] or "Not provided",
            "issue": state["primary_issue_text"] or issue["label"],
            "likely_cause": cause,
            "safety_level": issue["safety_level"],
            "diy_or_mechanic": issue["tag"],
            "checklist": issue["checklist"],
        }
        state["custom_solution"] = solution
        state["stage"] = "diagnosis_complete"
        observed = f" You mentioned: {'; '.join(state['answers'])}." if state["answers"] else ""
        message = (
            f"For {model}, {cause}{observed} Safety: {issue['safety']} "
            f"Next steps: {'; '.join(issue['checklist'])}. "
            "Would you like open service slots or help with another issue?"
        )
        return message, solution

    def _transition(self, state: dict, original: str, normalized: str) -> tuple[str, dict]:
        """Apply one user turn and return a grounded local answer plus optional fields."""
        model = find_car_model(normalized)
        category = find_issue(normalized)
        if model:
            state["car_model"] = model

        if state["stage"] == "ask_vehicle_and_issue":
            if category:
                state["issue_category"] = category
                state["primary_issue_text"] = original
                if not state["car_model"]:
                    state["stage"] = "ask_vehicle"
                    return "What make and model is the car? You can also share it later.", {}
                return self._followup(state, 0), {}
            if state["car_model"]:
                state["stage"] = "ask_issue"
                return f"Got it. You’re checking a {state['car_model']}. What problem or symptom are you noticing today?", {}
            state["issue_category"] = "general"
            state["primary_issue_text"] = original
            state["stage"] = "ask_vehicle"
            return "What make and model is the car? You can still describe the symptom while we continue.", {}

        if state["stage"] == "ask_issue":
            # Anti-stuck invariant: every non-empty answer advances, even unknown symptoms.
            state["primary_issue_text"] = original
            state["issue_category"] = category or "general"
            return self._followup(state, 0), {}

        if state["stage"] == "ask_vehicle":
            state["primary_issue_text"] = state["primary_issue_text"] or original
            state["issue_category"] = state["issue_category"] or category or "general"
            return self._followup(state, 0), {}

        if state["stage"] == "followup_1":
            state["answers"].append(original)
            return self._followup(state, 1), {}

        if state["stage"] == "followup_2":
            state["answers"].append(original)
            message, solution = self._diagnosis(state)
            return message, {"custom_solution": solution}

        # A completed diagnosis stays in context. New symptoms start another diagnostic
        # flow without replaying the greeting; cost/DIY questions get a direct answer.
        if any(word in normalized for word in ("cost", "price", "estimate")):
            return "Repair costs depend on the inspection findings and parts. Ask the service shop for a written estimate before approving work.", {}
        if any(word in normalized for word in ("detail", "check", "diy", "how")):
            checklist = state["custom_solution"]["checklist"] if state["custom_solution"] else issue_rules()["general"]["checklist"]
            return f"A practical next step is: {'; '.join(checklist)}. Stop if the vehicle feels unsafe.", {}
        if category:
            state["issue_category"] = category
            state["primary_issue_text"] = original
            state["answers"] = []
            state["asked_questions"] = []
            state["followup_index"] = 0
            state["custom_solution"] = None
            return self._followup(state, 0), {}
        if any(word in normalized for word in ("cost", "price", "estimate")):
            return "Costs vary with the inspection findings and parts. Ask the service shop for a written estimate before approving work.", {}
        if any(word in normalized for word in ("detail", "check", "diy", "how")):
            steps = state["custom_solution"]["checklist"] if state["custom_solution"] else issue_rules()["general"]["checklist"]
            return f"A safe next step is: {'; '.join(steps)}. Stop if the vehicle feels unsafe.", {}
        return "I’m here to help. Would you like more detail on the checks, open service slots, or help with another symptom?", {}

    async def reply(self, session_id: str, message: str) -> dict:
        original = message.strip()[:500]
        normalized = normalize_message(original)
        if not original:
            with self._lock:
                state = self.sessions.setdefault(session_id, _new_state())
                return self._response(session_id, state, "Tell me a little more about what you’re noticing.")

        with self._lock:
            state = self.sessions.setdefault(session_id, _new_state())
            if RESET_RE.search(normalized):
                self._reset(state)
                reply = "Let’s start fresh. What is the make and model of your car, and what problem are you experiencing today?"
                extras = {}
            elif SCHEDULE_RE.search(normalized):
                records = operations()
                slots = "; ".join(f"{item['day']}: {', '.join(item['slots'])}" for item in records["schedule"])
                reply = f"Here are the service openings: {slots}. I can still help with your current vehicle issue."
                extras = {"operations": records}
            else:
                reply, extras = self._transition(state, original, normalized)
            state["history"].append({"role": "user", "content": original})
            state["history"] = state["history"][-50:]
            snapshot = {**_public_state(state), "history": list(state["history"])}

        polished = await optional_llm_reply(reply, snapshot)
        with self._lock:
            state = self.sessions[session_id]
            if polished.strip().casefold() == state["last_reply"].strip().casefold():
                # A duplicate model/fallback response never escapes the session boundary.
                if reply.strip().casefold() != state["last_reply"].strip().casefold():
                    polished = reply
                elif "operations" in extras:
                    polished = "Those are the current sample service openings. Would another day be more useful?"
                elif state["stage"] == "ask_issue":
                    polished = self._followup(state, 0)
                elif state["stage"] == "followup_1":
                    polished = self._followup(state, 1)
                elif state["stage"] == "followup_2":
                    polished, extras = self._diagnosis(state)
                    extras = {"custom_solution": state["custom_solution"]}
                else:
                    polished = "I’m ready to keep helping. Would you like more detail, service slots, or a fresh symptom check?"
            state["last_reply"] = polished
            state["history"].append({"role": "assistant", "content": polished})
            state["history"] = state["history"][-50:]
            return self._response(session_id, state, polished, **extras)


async def optional_llm_reply(fallback: str, state: dict) -> str:
    """Polish a grounded turn with full session context; any provider issue falls back."""
    provider = os.getenv("LLM_PROVIDER", "openai").strip().casefold()
    key_name = "GEMINI_API_KEY" if provider == "gemini" else "OPENAI_API_KEY"
    api_key = os.getenv(key_name, "").strip()
    if not api_key or provider not in {"openai", "gemini"}:
        return fallback
    system = (
        "You are a calm vehicle service assistant. Rewrite the supplied grounded response in a concise, "
        "spoken-friendly way. Preserve its question or answer intent, safety guidance, and real schedule data. "
        "Do not add certainty, markdown, bullets, or new mechanical facts. Return only the spoken response."
    )
    context = json.dumps({key: state.get(key) for key in (
        "car_model", "issue_category", "primary_issue_text", "stage", "followup_index", "answers", "history",
    )}, ensure_ascii=False)
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8, connect=3)) as client:
            if provider == "gemini":
                model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                response = await client.post(url, params={"key": api_key}, json={
                    "system_instruction": {"parts": [{"text": system}]},
                    "contents": [{"role": "user", "parts": [{"text": f"Session context: {context}\nGrounded reply: {fallback}"}]}],
                    "generationConfig": {"maxOutputTokens": 180},
                })
                response.raise_for_status()
                text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
            else:
                messages = [{"role": "system", "content": system}]
                messages.extend({"role": item["role"], "content": item["content"]} for item in state["history"])
                messages.append({"role": "user", "content": f"Session state: {context}\nPolish this grounded reply: {fallback}"})
                response = await client.post("https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"}, json={
                        "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                        "messages": messages, "max_tokens": 180, "temperature": 0.2,
                    })
                response.raise_for_status()
                text = response.json()["choices"][0]["message"]["content"]
            clean = re.sub(r"[*#`]+", "", str(text)).replace("\n", " ").strip()
            return clean or fallback
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, AttributeError) as error:
        logger.info("Optional language provider fallback (%s)", type(error).__name__)
        return fallback
