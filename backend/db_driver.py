from __future__ import annotations

import sqlite3
import os
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator, Optional

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "auto_db.sqlite"



def _now_iso() -> str:
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


def _fmt_time(dt: datetime) -> str:
    return dt.strftime("%I:%M %p").lstrip("0")


@dataclass
class Car:
    vin: str
    make: str
    model: str
    year: int
    owner_name: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ServiceItem:
    service_id: str
    name: str
    category: str
    duration_minutes: int
    price_usd: float
    bay_type: str
    description: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Appointment:
    appointment_id: str
    vin: str
    service_name: str
    slot_date: str
    slot_time: str
    bay: str
    status: str
    notes: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DeliveryOrder:
    order_id: str
    part_name: str
    vin: str
    carrier: str
    status: str
    eta_iso: str
    eta_label: str
    location: str
    tracking_updated_at: str
    notes: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


AVAILABLE_SLOTS = ("09:00 AM", "10:30 AM", "12:00 PM", "02:00 PM", "03:30 PM", "05:00 PM")
BAYS = ("Bay 1", "Bay 2", "Express Bay")


class DatabaseDriver:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = str(db_path or os.getenv("VOICE_DB_PATH") or DEFAULT_DB_PATH)
        mode = os.getenv("VOICE_DATA_MODE", "demo").lower()
        if mode not in ("demo", "live"):
            raise ValueError("VOICE_DATA_MODE must be demo or live")
        self.mode = mode
        self._init_db()
        if mode == "demo":
            self._seed_defaults()

    @contextmanager
    def _get_connection(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS cars (
                    vin TEXT PRIMARY KEY,
                    make TEXT NOT NULL,
                    model TEXT NOT NULL,
                    year INTEGER NOT NULL,
                    owner_name TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT ''
                )
                """
            )
            # Safely migrate older 4-column cars tables
            existing_cols = {
                row["name"] for row in cursor.execute("PRAGMA table_info(cars)").fetchall()
            }
            if "owner_name" not in existing_cols:
                cursor.execute("ALTER TABLE cars ADD COLUMN owner_name TEXT NOT NULL DEFAULT ''")
            if "updated_at" not in existing_cols:
                cursor.execute("ALTER TABLE cars ADD COLUMN updated_at TEXT NOT NULL DEFAULT ''")

            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS services (
                    service_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    duration_minutes INTEGER NOT NULL,
                    price_usd REAL NOT NULL,
                    bay_type TEXT NOT NULL,
                    description TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS appointments (
                    appointment_id TEXT PRIMARY KEY,
                    vin TEXT NOT NULL DEFAULT '',
                    service_name TEXT NOT NULL,
                    slot_date TEXT NOT NULL,
                    slot_time TEXT NOT NULL,
                    bay TEXT NOT NULL,
                    status TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS deliveries (
                    order_id TEXT PRIMARY KEY,
                    part_name TEXT NOT NULL,
                    vin TEXT NOT NULL DEFAULT '',
                    carrier TEXT NOT NULL,
                    status TEXT NOT NULL,
                    eta_iso TEXT NOT NULL,
                    eta_label TEXT NOT NULL,
                    location TEXT NOT NULL,
                    tracking_updated_at TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT ''
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS slot_inventory (
                    slot_date TEXT NOT NULL,
                    slot_time TEXT NOT NULL,
                    bay TEXT NOT NULL,
                    duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0),
                    enabled INTEGER NOT NULL DEFAULT 1,
                    PRIMARY KEY (slot_date, slot_time, bay)
                )
                """
            )
            conn.commit()

    def _seed_defaults(self) -> None:
        now = datetime.now().astimezone()
        now_iso = _now_iso()
        today = now.strftime("%Y-%m-%d")
        tomorrow = (now + timedelta(days=1)).strftime("%Y-%m-%d")

        with self._get_connection() as conn:
            cursor = conn.cursor()

            if cursor.execute("SELECT COUNT(*) FROM cars").fetchone()[0] == 0:
                cursor.executemany(
                    """
                    INSERT INTO cars (vin, make, model, year, owner_name, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    [
                        ("1HGCM82633A004352", "Honda", "Accord", 2022, "Alex Rivera", now_iso),
                        ("MAJ6P1RL2NT001234", "Ford", "Endeavour", 2022, "Sam Patel", now_iso),
                        ("4T1B11HK5JU123456", "Toyota", "Camry", 2021, "Jordan Lee", now_iso),
                    ],
                )

            if cursor.execute("SELECT COUNT(*) FROM services").fetchone()[0] == 0:
                cursor.executemany(
                    """
                    INSERT INTO services (
                        service_id, name, category, duration_minutes, price_usd,
                        bay_type, description, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        ("SRV-OIL", "Full Synthetic Oil Change", "Maintenance", 45, 79.99, "Express Bay", "5W-30/0W-20 synthetic oil, new filter, and fluid top-off.", now_iso),
                        ("SRV-BRK", "Brake Inspection & Pad Replacement", "Brakes", 90, 189.00, "Bay 1", "Rotor measurement, caliper check, and ceramic pad installation.", now_iso),
                        ("SRV-TIR", "Tire Rotation & Balance", "Tires", 40, 44.99, "Express Bay", "4-wheel rotation, dynamic balancing, and tread depth report.", now_iso),
                        ("SRV-BAT", "Battery Test & AGM Replacement", "Electrical", 30, 219.00, "Express Bay", "Load testing, alternator check, and terminal corrosion cleaning.", now_iso),
                        ("SRV-DGN", "Engine OBD-II Diagnostics", "Diagnostics", 60, 95.00, "Bay 2", "Check-engine scan, live sensor telemetry, and written fault summary.", now_iso),
                        ("SRV-ALN", "4-Wheel Alignment", "Tires", 75, 119.00, "Bay 2", "Laser camber, caster, and toe calibration with printout.", now_iso),
                        ("SRV-AC", "AC Recharge & Leak Check", "Climate", 60, 139.00, "Bay 1", "Pressure test, refrigerant recovery/recharge, and vent temp verification.", now_iso),
                    ],
                )

            if cursor.execute("SELECT COUNT(*) FROM appointments").fetchone()[0] == 0:
                cursor.executemany(
                    """
                    INSERT INTO appointments (
                        appointment_id, vin, service_name, slot_date, slot_time,
                        bay, status, notes, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        ("APT-201", "MAJ6P1RL2NT001234", "Brake Inspection & Pad Replacement", today, "10:30 AM", "Bay 1", "confirmed", "Customer requested front ceramic pads.", now_iso),
                        ("APT-202", "1HGCM82633A004352", "Full Synthetic Oil Change", today, "02:00 PM", "Express Bay", "confirmed", "Waiting in lounge.", now_iso),
                        ("APT-203", "4T1B11HK5JU123456", "Engine OBD-II Diagnostics", tomorrow, "09:00 AM", "Bay 2", "confirmed", "Intermittent O2 sensor code.", now_iso),
                    ],
                )

            if cursor.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0] == 0:
                eta_1 = now + timedelta(minutes=45)
                eta_2 = now + timedelta(hours=3, minutes=20)
                eta_3 = now - timedelta(minutes=15)
                eta_4 = now + timedelta(days=1, hours=2)
                cursor.executemany(
                    """
                    INSERT INTO deliveries (
                        order_id, part_name, vin, carrier, status,
                        eta_iso, eta_label, location, tracking_updated_at, notes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            "ORD-1001",
                            "Duralast Gold Ceramic Brake Pads (Front)",
                            "MAJ6P1RL2NT001234",
                            "AutoZone Express Van #4",
                            "out_for_delivery",
                            eta_1.replace(microsecond=0).isoformat(),
                            f"Today by {_fmt_time(eta_1)}",
                            "2.4 mi away · Main St Corridor",
                            now_iso,
                            "Driver confirmed stop #3 of 5.",
                        ),
                        (
                            "ORD-1002",
                            "Mobil 1 5W-30 Oil & Filter Kit",
                            "1HGCM82633A004352",
                            "Regional Hub Courier",
                            "in_transit",
                            eta_2.replace(microsecond=0).isoformat(),
                            f"Today by {_fmt_time(eta_2)}",
                            "Departed North Distribution Center",
                            now_iso,
                            "On schedule for afternoon bay slot.",
                        ),
                        (
                            "ORD-1003",
                            "Optima AGM Battery Group 35",
                            "4T1B11HK5JU123456",
                            "Store Counter Pickup",
                            "ready_for_pickup",
                            eta_3.replace(microsecond=0).isoformat(),
                            "Ready now (Counter B)",
                            "AutoZone Service Desk · Bin 14",
                            now_iso,
                            "Held for 48 hours under order ORD-1003.",
                        ),
                        (
                            "ORD-1004",
                            "Timing Belt & Water Pump Kit",
                            "MAJ6P1RL2NT001234",
                            "FreightLine Ground",
                            "delayed",
                            eta_4.replace(microsecond=0).isoformat(),
                            f"Tomorrow by {_fmt_time(eta_4)}",
                            "Weather hold · Interstate Hub",
                            now_iso,
                            "Delayed ~6 hrs due to regional hub backlog.",
                        ),
                    ],
                )

            conn.commit()

    # ── Vehicles ─────────────────────────────────────────────────────────────

    def create_car(
        self,
        vin: str,
        make: str,
        model: str,
        year: int,
        owner_name: str = "",
    ) -> Car:
        clean_vin = vin.strip().upper()
        now_iso = _now_iso()
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO cars (vin, make, model, year, owner_name, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (clean_vin, make.strip(), model.strip(), int(year), owner_name.strip(), now_iso),
            )
            conn.commit()
        return Car(
            vin=clean_vin,
            make=make.strip(),
            model=model.strip(),
            year=int(year),
            owner_name=owner_name.strip(),
            updated_at=now_iso,
        )

    def get_car_by_vin(self, vin: str) -> Optional[Car]:
        clean_vin = vin.strip().upper()
        if not clean_vin:
            return None
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT vin, make, model, year, owner_name, updated_at FROM cars WHERE UPPER(vin) = ?",
                (clean_vin,),
            ).fetchone()
        if not row:
            return None
        return Car(**dict(row))

    def list_cars(self) -> list[Car]:
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT vin, make, model, year, owner_name, updated_at FROM cars ORDER BY updated_at DESC"
            ).fetchall()
        return [Car(**dict(r)) for r in rows]

    def find_cars_by_query(self, query: str) -> list[Car]:
        q = f"%{query.strip().lower()}%"
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT vin, make, model, year, owner_name, updated_at FROM cars
                WHERE LOWER(vin) LIKE ? OR LOWER(make) LIKE ? OR LOWER(model) LIKE ? OR LOWER(owner_name) LIKE ?
                """,
                (q, q, q, q),
            ).fetchall()
        return [Car(**dict(r)) for r in rows]

    # ── Services ─────────────────────────────────────────────────────────────

    def list_services(self, query: str = "") -> list[ServiceItem]:
        with self._get_connection() as conn:
            if query.strip():
                q = f"%{query.strip().lower()}%"
                rows = conn.execute(
                    """
                    SELECT * FROM services
                    WHERE LOWER(name) LIKE ? OR LOWER(category) LIKE ? OR LOWER(description) LIKE ?
                    ORDER BY name
                    """,
                    (q, q, q),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM services ORDER BY category, name").fetchall()
        return [ServiceItem(**dict(r)) for r in rows]

    # ── Schedule & Appointments ──────────────────────────────────────────────

    def normalize_date(self, day: str) -> str:
        raw = (day or "today").strip().lower()
        now = datetime.now().astimezone()
        if raw in ("today", "now", ""):
            return now.strftime("%Y-%m-%d")
        if raw == "tomorrow":
            return (now + timedelta(days=1)).strftime("%Y-%m-%d")
        try:
            datetime.strptime(raw, "%Y-%m-%d")
            return raw
        except ValueError as exc:
            raise ValueError("Use today, tomorrow, or a valid YYYY-MM-DD date.") from exc

    def list_appointments(self, slot_date: str | None = None) -> list[Appointment]:
        with self._get_connection() as conn:
            if slot_date:
                rows = conn.execute(
                    """
                    SELECT * FROM appointments
                    WHERE slot_date = ? AND status != 'cancelled'
                    ORDER BY slot_date, slot_time
                    """,
                    (slot_date,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM appointments
                    WHERE status != 'cancelled'
                    ORDER BY slot_date, slot_time
                    """
                ).fetchall()
        return [Appointment(**dict(r)) for r in rows]

    def get_appointment(self, appointment_id: str) -> Optional[Appointment]:
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM appointments WHERE UPPER(appointment_id) = ?",
                (appointment_id.strip().upper(),),
            ).fetchone()
        return Appointment(**dict(row)) if row else None

    def get_open_slots(self, slot_date: str) -> list[str]:
        if self.mode == "live":
            with self._get_connection() as conn:
                slots = {row["slot_time"] for row in conn.execute(
                    "SELECT slot_time FROM slot_inventory WHERE slot_date = ? AND enabled = 1", (slot_date,)
                )}
                valid = []
                for slot in slots:
                    try:
                        parsed = datetime.strptime(slot, "%I:%M %p")
                    except ValueError:
                        continue
                    if parsed.strftime("%I:%M %p") != slot:
                        continue
                    if self._available_bays(conn, slot_date, slot):
                        valid.append((parsed.time(), slot))
                return [slot for _, slot in sorted(valid)]
        booked = self.list_appointments(slot_date)
        taken_per_slot: dict[str, set[str]] = {}
        for apt in booked:
            taken_per_slot.setdefault(apt.slot_time, set()).add(apt.bay)
        return [slot for slot in AVAILABLE_SLOTS if set(BAYS) - taken_per_slot.get(slot, set())]

    def normalize_slot(self, raw: str) -> str:
        try:
            slot = datetime.strptime(raw.strip().upper(), "%I:%M %p").strftime("%I:%M %p")
        except ValueError as exc:
            raise ValueError("Please provide a valid time with AM or PM.") from exc
        if self.mode == "demo" and slot not in AVAILABLE_SLOTS:
            raise ValueError("That time is not a service slot.")
        return slot

    def _available_bays(self, conn: sqlite3.Connection, day: str, slot: str,
                        service: str | None = None, exclude: str = "") -> list[str]:
        duration = 1
        required_bay = "any"
        if service:
            row = conn.execute("SELECT duration_minutes, bay_type FROM services WHERE name = ?", (service,)).fetchone()
            if not row or row["duration_minutes"] <= 0:
                return []
            duration = row["duration_minutes"]
            required_bay = row["bay_type"].strip().lower()

        def compatible(bay: str) -> bool:
            return required_bay in ("any", "any bay") or bay.lower() == required_bay

        if self.mode == "demo":
            used = {row["bay"] for row in conn.execute(
                "SELECT bay FROM appointments WHERE slot_date = ? AND slot_time = ? "
                "AND status != 'cancelled' AND appointment_id != ?", (day, slot, exclude),
            )}
            return [bay for bay in BAYS if bay not in used and compatible(bay)]

        inventory = conn.execute(
            "SELECT bay, duration_minutes FROM slot_inventory WHERE slot_date = ? AND slot_time = ? AND enabled = 1",
            (day, slot),
        ).fetchall()
        start = datetime.strptime(f"{day} {slot}", "%Y-%m-%d %I:%M %p")
        end = start + timedelta(minutes=duration)
        booked = conn.execute(
            "SELECT a.bay, a.slot_time, s.duration_minutes FROM appointments a "
            "LEFT JOIN services s ON s.name = a.service_name "
            "WHERE a.slot_date = ? AND a.status != 'cancelled' AND a.appointment_id != ?", (day, exclude),
        ).fetchall()
        busy = set()
        for row in booked:
            try:
                other_start = datetime.strptime(f"{day} {row['slot_time']}", "%Y-%m-%d %I:%M %p")
                if not row["duration_minutes"] or row["duration_minutes"] < 0:
                    busy.add(row["bay"])
                elif other_start < end and start < other_start + timedelta(minutes=row["duration_minutes"]):
                    busy.add(row["bay"])
            except (ValueError, TypeError, OverflowError):
                busy.add(row["bay"])
        return [row["bay"] for row in inventory if row["duration_minutes"] >= duration
                and row["bay"] not in busy and compatible(row["bay"])]

    def book_appointment(
        self,
        *,
        service_name: str,
        slot_date: str,
        slot_time: str,
        vin: str = "",
        notes: str = "",
    ) -> Appointment:
        norm_date = self.normalize_date(slot_date)
        matched_slot = self.normalize_slot(slot_time)

        now_iso = _now_iso()
        with self._get_connection() as conn:
            # Check capacity and allocate a bay in the same write transaction.
            conn.execute("BEGIN IMMEDIATE")
            bays = self._available_bays(conn, norm_date, matched_slot, service_name)
            bay = next(iter(bays), None)
            if bay is None:
                raise ValueError(f"Slot {matched_slot} on {norm_date} is fully booked.")
            count = conn.execute("SELECT COUNT(*) FROM appointments").fetchone()[0]
            apt_id = f"APT-{201 + count}"
            while conn.execute(
                "SELECT 1 FROM appointments WHERE appointment_id = ?", (apt_id,)
            ).fetchone():
                count += 1
                apt_id = f"APT-{201 + count}"
            conn.execute(
                """
                INSERT INTO appointments (
                    appointment_id, vin, service_name, slot_date, slot_time,
                    bay, status, notes, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    apt_id,
                    vin.strip().upper(),
                    service_name.strip(),
                    norm_date,
                    matched_slot,
                    bay,
                    "confirmed",
                    notes.strip(),
                    now_iso,
                ),
            )
            conn.commit()
        return Appointment(
            appointment_id=apt_id,
            vin=vin.strip().upper(),
            service_name=service_name.strip(),
            slot_date=norm_date,
            slot_time=matched_slot,
            bay=bay,
            status="confirmed",
            notes=notes.strip(),
            updated_at=now_iso,
        )

    def reschedule_appointment(
        self, appointment_id: str, new_date: str, new_time: str
    ) -> Optional[Appointment]:
        norm_id = appointment_id.strip().upper()
        norm_date = self.normalize_date(new_date)
        matched_slot = self.normalize_slot(new_time)
        now_iso = _now_iso()
        with self._get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM appointments WHERE UPPER(appointment_id) = ?",
                (norm_id,),
            ).fetchone()
            if not row or row["status"] == "cancelled":
                return None
            bays = self._available_bays(conn, norm_date, matched_slot, row["service_name"], norm_id)
            bay = next(iter(bays), None)
            if bay is None:
                raise ValueError(f"Slot {matched_slot} on {norm_date} is fully booked.")
            conn.execute(
                """
                UPDATE appointments
                SET slot_date = ?, slot_time = ?, bay = ?, status = 'rescheduled', updated_at = ?
                WHERE UPPER(appointment_id) = ?
                """,
                (norm_date, matched_slot, bay, now_iso, norm_id),
            )
            conn.commit()
            updated = conn.execute(
                "SELECT * FROM appointments WHERE UPPER(appointment_id) = ?",
                (norm_id,),
            ).fetchone()
        return Appointment(**dict(updated))

    def cancel_appointment(self, appointment_id: str) -> Optional[Appointment]:
        norm_id = appointment_id.strip().upper()
        now_iso = _now_iso()
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM appointments WHERE UPPER(appointment_id) = ?",
                (norm_id,),
            ).fetchone()
            if not row:
                return None
            conn.execute(
                "UPDATE appointments SET status = 'cancelled', updated_at = ? WHERE UPPER(appointment_id) = ?",
                (now_iso, norm_id),
            )
            conn.commit()
            updated = conn.execute(
                "SELECT * FROM appointments WHERE UPPER(appointment_id) = ?",
                (norm_id,),
            ).fetchone()
        return Appointment(**dict(updated))

    # ── Deliveries & ETAs ────────────────────────────────────────────────────

    def get_delivery(self, order_id: str) -> Optional[DeliveryOrder]:
        clean = order_id.strip().upper().replace(" ", "-")
        if clean.isdigit():
            clean = f"ORD-{clean}"
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM deliveries WHERE UPPER(order_id) = ?",
                (clean,),
            ).fetchone()
        if not row:
            return None
        return DeliveryOrder(**dict(row))

    def list_deliveries(self, vin: str = "") -> list[DeliveryOrder]:
        with self._get_connection() as conn:
            if vin.strip():
                rows = conn.execute(
                    "SELECT * FROM deliveries WHERE UPPER(vin) = ? ORDER BY order_id",
                    (vin.strip().upper(),),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM deliveries ORDER BY order_id").fetchall()
        return [DeliveryOrder(**dict(r)) for r in rows]
