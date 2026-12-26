"""Small adapter for diagnostic presets and local workshop records."""
from __future__ import annotations

from datetime import datetime, timedelta

from diagnostics import SOLUTIONS, get_solution, match_solution
from server import db


def solution_list() -> list[dict]:
    return [item.public() for item in SOLUTIONS]


def assess(symptoms: str, preset_id: str = "") -> dict:
    solution = get_solution(preset_id) if preset_id else match_solution(symptoms)
    if preset_id and solution is None:
        raise ValueError("That diagnostic preset is unavailable.")
    return {"solution": solution.public() if solution else None,
            "message": "" if solution else "Add symptoms, warning lights, or vehicle details to get a useful check."}


def operations() -> dict:
    now = datetime.now().astimezone()
    days = [now.date().isoformat(), (now + timedelta(days=1)).date().isoformat()]
    schedule = []
    for day in days:
        slots = db.get_open_slots(day)
        if day == days[0]:
            slots = [slot for slot in slots if datetime.strptime(slot, "%I:%M %p").time() > now.time().replace(tzinfo=None)]
        schedule.append({"date": day, "slots": slots})
    deliveries = [{"order_id": item.order_id, "part_name": item.part_name,
                   "status": item.status, "eta_iso": item.eta_iso,
                   "updated_at": item.tracking_updated_at} for item in db.list_deliveries()]
    return {"data_mode": db.mode, "schedule": schedule, "deliveries": deliveries}
