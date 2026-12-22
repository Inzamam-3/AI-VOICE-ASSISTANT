"""Source-backed answers and explicitly confirmed local changes."""
from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Literal

from db_driver import DatabaseDriver
from knowledge import explain

Intent = Literal["time", "schedule", "delivery", "services", "tutorial", "vehicle", "unknown"]


@dataclass(frozen=True)
class Source:
    label: str
    detail: str
    url: str = ""


@dataclass(frozen=True)
class Answer:
    text: str
    sources: tuple[Source, ...] = ()

    def source_payload(self) -> list[dict[str, str]]:
        return [asdict(source) for source in self.sources]


CLARIFY = Answer("I didn’t catch that clearly. Could you repeat it?")
UNKNOWN = Answer("I can check the local schedule, deliveries, services, or vehicles. What would you like to check?")
_ORDER = re.compile(r"\b(?:ORD[\s-]*\d{3,}|order\s+(?:number\s+|id\s+)?\d{3,})\b", re.I)
_VIN = re.compile(r"\b[A-HJ-NPR-Z0-9]{17}\b", re.I)
_ISO = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_APPOINTMENT = re.compile(r"\bAPT[\s-]*\d+\b", re.I)
_TIME = re.compile(r"\b(0?[1-9]|1[0-2])(?::([0-5]\d))?\s*(am|pm)\b", re.I)
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def detect_intent(text: str) -> Intent:
    q = text.lower()
    if _ORDER.search(text) or re.search(r"\b(delivery|deliveries|shipment|tracking|order|eta|shipped)\b", q):
        return "delivery"
    if re.search(r"\b(youtube|tutorial|video|chapter|timestamp)\b", q):
        return "tutorial"
    if _APPOINTMENT.search(text) or re.search(r"\b(schedule|appointment|appointments|slot|slots|booking|available|availability|bay|reschedule)\b", q):
        return "schedule"
    if _VIN.search(text) or re.search(r"\b(vin|vehicle|car|profile)\b", q):
        return "vehicle"
    if re.search(r"\b(service|services|price|prices|cost|oil change|brake|tire|battery|diagnostic|alignment)\b", q):
        return "services"
    if re.search(r"\b(time|date|day|clock)\b", q) and re.search(r"\b(now|current|today|what|tell)\b", q):
        return "time"
    return "unknown"


def requested_date(text: str, now: datetime) -> str:
    dates = _ISO.findall(text)
    if dates:
        if len(set(dates)) != 1:
            raise ValueError("Please give me one date to check.")
        return datetime.strptime(dates[0], "%Y-%m-%d").date().isoformat()
    q = text.lower()
    if "tomorrow" in q:
        return (now + timedelta(days=1)).date().isoformat()
    days = [i for i, name in enumerate(_WEEKDAYS) if re.search(rf"\b{name}\b", q)]
    if len(days) > 1:
        raise ValueError("Please give me one date to check.")
    if days:
        delta = (days[0] - now.weekday()) % 7
        if delta == 0 and "next" in q:
            delta = 7
        return (now + timedelta(days=delta)).date().isoformat()
    if re.search(r"\b(next week|weekend|next month|yesterday|last week)\b", q):
        raise ValueError("Please give me a specific date in year-month-day format.")
    if re.search(r"\b(january|february|march|april|may|june|july|august|september|october|november|december|days? from|in \d+ days?)\b", q):
        raise ValueError("Please give me a specific date in year-month-day format.")
    return now.date().isoformat()


class GroundedOperations:
    """One instance per room. Follow-ups reuse only an explicitly resolved order ID."""

    def __init__(self, db: DatabaseDriver) -> None:
        self.db = db
        self.last_order: str | None = None
        self.awaiting_order = False
        self.pending: tuple[str, dict[str, str], float] | None = None

    def _change(self, text: str, now: datetime) -> Answer | None:
        """Prepare a change from explicit fields, then require a separate confirmation."""
        q = text.strip().lower()
        if self.pending and re.fullmatch(r"(confirm|yes confirm|never mind|nevermind|no)", q.rstrip(".!")):
            operation, fields, expires = self.pending
            self.pending = None
            if q.rstrip(".!") in ("never mind", "nevermind", "no"):
                return Answer("The change was cancelled.")
            if time.monotonic() > expires:
                return Answer("That confirmation expired. Please request the change again.")
            if operation in ("book", "reschedule") and datetime.strptime(
                f"{fields['date']} {fields['time']}", "%Y-%m-%d %I:%M %p"
            ) <= now.replace(tzinfo=None):
                return Answer("That time has passed. Please choose a future slot.")
            try:
                if operation == "book":
                    result = self.db.book_appointment(service_name=fields["service"],
                        slot_date=fields["date"], slot_time=fields["time"])
                elif operation == "reschedule":
                    result = self.db.reschedule_appointment(fields["id"], fields["date"], fields["time"])
                    if not result:
                        return Answer("That active appointment was not found.")
                elif operation == "vehicle":
                    car = self.db.create_car(fields["vin"], fields["make"], fields["model"], int(fields["year"]))
                    return Answer(f"The vehicle profile for the {car.year} {car.make} {car.model} was created.",
                                  (Source("Local vehicle record", f"Updated {car.updated_at}"),))
                else:
                    result = self.db.cancel_appointment(fields["id"])
                if not result:
                    return Answer("That appointment was not found.")
                return Answer(f"Appointment {result.appointment_id} is {result.status}.",
                              (Source("Local schedule", f"{result.appointment_id} · {result.updated_at}"),))
            except (ValueError, sqlite3.IntegrityError) as exc:
                return Answer(f"I couldn’t make that change. {exc}")
        self.pending = None
        if re.search(r"\bcreate (a )?(vehicle|car|profile)\b", q):
            vin = _VIN.search(text)
            details = re.search(r"\bmake\s+([a-z0-9-]+)\s+model\s+([a-z0-9 -]+?)\s+year\s+(\d{4})\b", text, re.I)
            if not vin or not details:
                return Answer("Please provide the 17-character VIN, then make, model, and year.")
            make, model, year = details.groups()
            if not 1950 <= int(year) <= now.year + 2:
                return Answer("Please check the vehicle year.")
            if self.db.get_car_by_vin(vin.group()):
                return Answer("That VIN already has a local vehicle record.")
            self.pending = ("vehicle", {"vin": vin.group().upper(), "make": make, "model": model.strip(),
                                      "year": year}, time.monotonic() + 120)
            return Answer(f"Please say confirm to create the {year} {make} {model}, or say no to stop.")
        action = re.search(r"\b(book|reschedule|cancel|move)\b", q)
        if not action:
            return None
        operation = {"move": "reschedule"}.get(action.group(), action.group())
        apt = _APPOINTMENT.search(text)
        if operation != "book":
            if not apt:
                return Answer("Which appointment ID should I change?")
            existing = self.db.get_appointment(apt.group().replace(" ", "-"))
            if not existing or existing.status == "cancelled":
                return Answer("That active appointment was not found.")
        if operation == "cancel":
            assert apt
            fields = {"id": existing.appointment_id}
            summary = f"cancel appointment {existing.appointment_id}"
        else:
            match = _TIME.search(text)
            has_date = bool(_ISO.search(text) or re.search(r"\b(today|tomorrow|" + "|".join(_WEEKDAYS) + r")\b", q))
            if not match or not has_date:
                return Answer("Please give the date and time, including AM or PM.")
            try:
                day = requested_date(text, now)
            except ValueError:
                return Answer("Please give a date in year-month-day format.")
            slot = f"{int(match.group(1)):02}:{match.group(2) or '00'} {match.group(3).upper()}"
            try:
                self.db.normalize_slot(slot)
            except ValueError:
                return Answer("That time is not a service slot. Please check the available schedule.")
            at = datetime.strptime(f"{day} {slot}", "%Y-%m-%d %I:%M %p")
            if at <= now.replace(tzinfo=None):
                return Answer("Please choose a future date and time.")
            fields = {"date": day, "time": slot}
            if operation == "book":
                words = ("oil", "brake", "tire", "battery", "diagnostic", "alignment", "ac recharge")
                terms = [w for w in words if w in q]
                services = [s for s in self.db.list_services()
                            if s.name.lower() in q or any(w in s.name.lower() for w in terms)]
                if len(services) != 1:
                    return Answer("Please specify one service from the local catalog.")
                fields["service"] = services[0].name
                summary = f"book {services[0].name} on {day} at {slot}"
            else:
                assert apt
                fields["id"] = existing.appointment_id
                summary = f"reschedule {existing.appointment_id} to {day} at {slot}"
        self.pending = (operation, fields, time.monotonic() + 120)
        return Answer(f"Please say confirm to {summary}, or say no to stop.")

    def answer(self, text: str, intent: Intent | None = None, *, now: datetime | None = None) -> Answer:
        answer = self._answer(text, intent, now=now)
        if self.db.mode == "demo" and any(s.label.startswith("Local ") for s in answer.sources):
            sources = tuple(Source(s.label + " (demo)", s.detail, s.url) if s.label.startswith("Local ") else s
                            for s in answer.sources)
            return Answer(answer.text + " This is demo data.", sources)
        return answer

    def _answer(self, text: str, intent: Intent | None = None, *, now: datetime | None = None) -> Answer:
        now = now or datetime.now().astimezone()
        q = text.lower().strip()
        kind = "delivery" if self.awaiting_order and re.fullmatch(r"\d{3,}", q) else intent or detect_intent(text)
        change = self._change(text, now)
        if change is not None:
            return change
        if kind == "time":
            return Answer(f"It is {now.strftime('%A, %B %d at %I:%M %p %Z')}.", (Source("System clock", now.isoformat()),))
        if kind == "schedule":
            apt = _APPOINTMENT.search(text)
            if apt:
                record = self.db.get_appointment(apt.group().replace(" ", "-"))
                if not record:
                    return Answer("That appointment was not found in the local schedule.")
                return Answer(f"{record.appointment_id} is {record.status} for {record.service_name} on {record.slot_date} at {record.slot_time}.",
                              (Source("Local schedule", f"{record.appointment_id} · {record.updated_at}"),))
            if re.search(r"\b(my|existing|booked)\b", q) and not re.search(r"\b(open|available|availability|slots)\b", q):
                return Answer("What is the appointment ID? It starts with APT.")
            try:
                day = requested_date(text, now)
            except ValueError:
                return Answer("Which date should I check? Please use year, month, and day.")
            slots = self.db.get_open_slots(day)
            if day == now.date().isoformat():
                slots = [s for s in slots if datetime.strptime(s, "%I:%M %p").time() > now.time().replace(tzinfo=None)]
            elif day < now.date().isoformat():
                return Answer("That date is in the past. Which upcoming date should I check?")
            source = (Source("Local schedule", f"{day} · checked {now.strftime('%H:%M %Z')}"),)
            if not slots:
                return Answer(f"There are no open slots on {day} in the local schedule.", source)
            return Answer(f"Open slots on {day} are {', '.join(slots)}.", source)
        if kind == "delivery":
            match = _ORDER.search(text)
            order_id = None
            if match:
                digits = re.search(r"\d+", match.group())
                order_id = f"ORD-{digits.group()}" if digits else None
            elif re.fullmatch(r"\d{3,}", q):
                order_id = f"ORD-{q}"
            elif self.last_order and re.search(r"\b(it|that|its|there)\b", q):
                order_id = self.last_order
            if not order_id:
                if re.search(r"\b(all|list|active)\b", q):
                    orders = self.db.list_deliveries()
                    if not orders:
                        return Answer("There are no delivery records in the local database.")
                    return Answer("Local delivery records are " + "; ".join(f"{o.order_id}: {o.status.replace('_', ' ')}" for o in orders) + ".",
                                  (Source("Local deliveries", "Order status records"),))
                self.awaiting_order = True
                return Answer("What is the order ID? For example, O R D followed by the order number.")
            self.awaiting_order = False
            order = self.db.get_delivery(order_id)
            if not order:
                self.last_order = None
                return Answer(f"I couldn’t find {order_id} in the local delivery records.", (Source("Local deliveries", "No matching order"),))
            self.last_order = order.order_id
            try:
                recorded_eta = datetime.fromisoformat(order.eta_iso)
                if recorded_eta.tzinfo is None:
                    raise ValueError("ETA has no timezone")
                eta = recorded_eta.astimezone(now.tzinfo)
                eta_text = eta.strftime("%A, %B %d at %I:%M %p %Z")
            except (ValueError, TypeError):
                eta_text = ""
            status = order.status.replace("_", " ")
            text_out = f"{order.order_id} is marked {status} in the local record."
            if eta_text and status.lower() not in ("delivered", "cancelled", "canceled"):
                text_out += f" The recorded ETA is {eta_text}."
                if eta < now:
                    text_out += " That time has passed, so the record may be stale."
            return Answer(text_out, (Source("Local delivery record", f"{order.order_id} · updated {order.tracking_updated_at}"),))
        if kind == "services":
            services = self.db.list_services()
            keywords = ("oil", "brake", "tire", "battery", "diagnostic", "alignment", "ac", "air conditioning")
            hits = [k for k in keywords if re.search(rf"\b{re.escape(k)}\b", q)]
            if hits:
                services = [s for s in services if any(k in f"{s.name} {s.category} {s.description}".lower() for k in hits)]
            elif not re.search(r"\b(all|list|services|offer)\b", q):
                return Answer("Which service would you like a price for?")
            if not services:
                return Answer("I couldn’t find a matching service in the local catalog.")
            lines = [f"{s.name} is ${s.price_usd:.2f} and takes {s.duration_minutes} minutes" for s in services]
            return Answer("; ".join(lines) + ".", (Source("Local service catalog", f"{len(services)} matching services"),))
        if kind == "vehicle":
            vin = _VIN.search(text)
            if not vin:
                return Answer("Please provide the full 17-character VIN so I can check the vehicle record.")
            car = self.db.get_car_by_vin(vin.group())
            if not car:
                return Answer("I couldn’t find that VIN in the local vehicle records.")
            return Answer(f"The record shows a {car.year} {car.make} {car.model}.", (Source("Local vehicle record", f"Updated {car.updated_at}"),))
        if kind == "tutorial":
            return Answer(explain(text))
        if re.fullmatch(r"(hi|hello|hey|good morning|good afternoon|thanks|thank you)[.! ]*", q):
            return Answer("Hello. I can check schedules, deliveries, services, and vehicles. What would you like to know?")
        return UNKNOWN
