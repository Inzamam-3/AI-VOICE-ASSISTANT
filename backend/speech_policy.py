"""Conservative decisions for locally decoded speech. Scores are heuristics."""
from __future__ import annotations

import math
import os
import re
from typing import Literal

Decision = Literal["accept", "confirm", "repeat"]

AUTOMOTIVE_HOTWORDS = (
    "alternator, starter, battery, crank, coolant, radiator, thermostat, brake pads, "
    "brake fluid, caliper, ABS, OBD, OBD-II, misfire, spark plugs, ignition coil, "
    "suspension, strut, alignment, tire pressure, refrigerant, delivery, schedule, ETA, "
    "relay, brake rotor, brake disc, wheel alignment, check engine light"
)

# Whisper accepts vocabulary hints, not an accent embedding. These regional
# terms help it recognize the vocabulary people commonly use in each locale.
SPEECH_PROFILES = {
    "en-US": "hood, trunk, tire, brake rotor, check engine light",
    "en-GB": "bonnet, boot, tyre, brake disc, engine warning light",
    "en-IN": "bonnet, boot, tyre, service centre, check engine light",
    "en-AU": "bonnet, boot, tyre, brake disc, engine warning light",
}


def profile_hints(profile: str | None, base: str) -> str:
    regional = SPEECH_PROFILES.get(profile or "", "")
    return ", ".join(part for part in (base, regional) if part)[:900]


def confirmation_threshold() -> float:
    try:
        value = float(os.getenv("WHISPER_CONFIRM_THRESHOLD", "0.82"))
        return min(1.0, max(0.45, value)) if math.isfinite(value) else 0.82
    except ValueError:
        return 0.82


def speech_decision(meta: dict, threshold: float | None = None) -> Decision:
    """Never promote silence, repetition or failed decodes into a user turn."""
    text = str(meta.get("text") or "").strip()
    try:
        confidence = float(meta.get("confidence", 0))
    except (TypeError, ValueError):
        return "repeat"
    if not math.isfinite(confidence) or not any(char.isalnum() for char in text):
        return "repeat"
    reason = str(meta.get("reason", ""))
    if not meta.get("accepted"):
        # A plausible but uncertain hypothesis may be edited by the user.
        if reason.startswith("low_confidence") and confidence >= 0.30:
            return "confirm"
        return "repeat"
    if float(meta.get("no_speech_prob", 0.0)) > 0.45:
        return "confirm"
    # Common automotive homophones can change the meaning of a request.
    # Ask the speaker to confirm these hypotheses without rewriting them.
    if re.search(r"\b(wiring light|break pads|break rotor|break fluid)\b", text, re.I):
        return "confirm"
    return "accept" if confidence > (threshold if threshold is not None else confirmation_threshold()) else "confirm"
