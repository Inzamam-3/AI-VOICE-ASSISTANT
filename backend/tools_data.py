"""Read the small, local vehicle knowledge and workshop sample file."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "vehicle_kb.json"


@lru_cache(maxsize=1)
def load_data() -> dict:
    return json.loads(DATA_PATH.read_text(encoding="utf-8"))


def issue_rules() -> dict:
    return load_data()["issues"]


def solution_presets() -> list[dict]:
    return [{"id": key, "label": key.replace("_", " ").title(), "terms": value["terms"]}
            for key, value in issue_rules().items()]


def operations() -> dict:
    data = load_data()
    return {"schedule": data["schedule"], "deliveries": data["deliveries"]}
