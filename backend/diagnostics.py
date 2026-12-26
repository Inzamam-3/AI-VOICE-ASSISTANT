"""Curated, conservative vehicle triage. These are possibilities, not diagnoses."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Solution:
    id: str
    title: str
    category: str
    urgency: str
    summary: str
    causes: tuple[str, ...]
    safety: tuple[str, ...]
    tools: tuple[str, ...]
    diy: tuple[str, ...]
    mechanic: tuple[str, ...]
    questions: tuple[str, ...]
    checklist: tuple[str, ...]

    def public(self) -> dict:
        return asdict(self)


SOLUTIONS = (
    Solution("starting", "Car won’t start", "Starting", "check",
        "First distinguish a no-crank condition from an engine that cranks without starting.",
        ("Low 12 V battery charge", "Starter or interlock issue", "Fuel, ignition or sensing fault"),
        ("Park securely and avoid repeated long starting attempts.",
         "If you smell fuel or see smoke, stop and move away."),
        ("Owner’s manual", "Flashlight"),
        ("Note whether the engine turns over, clicks or stays silent.",
         "Record dash warnings and whether the lights dim during the attempt."),
        ("Request a battery and starting-system test if it remains unresolved.",),
        ("Does the engine turn over or only click?", "What are the make, model, year and fuel type?"),
        ("Record starting sounds", "Note dashboard warnings", "Arrange a starting-system test")),
    Solution("no-crank", "Engine won’t crank", "Starting", "check",
        "A no-crank condition can have several electrical or starting-system causes.",
        ("Low 12 V battery charge", "Poor battery connection", "Starter or start-interlock fault"),
        ("Park securely and switch off accessories.", "Stop if the battery is swollen, leaking or hot."),
        ("Flashlight", "Vehicle owner’s manual"),
        ("Note whether the dash lights dim or a click is heard when starting.",
         "With the vehicle off, visually check for obvious corrosion without touching terminals."),
        ("Ask for a battery load test and starting-system diagnosis if it persists.",),
        ("Do the dash lights dim, and is there a click?", "What are the make, model, year and fuel type?"),
        ("Record dash lights and sounds", "Check for visible battery damage", "Arrange a battery or starter test if unresolved")),
    Solution("crank-no-start", "Cranks but won’t start", "Starting", "check",
        "Cranking without starting can involve fuel, ignition, sensing or other systems.",
        ("Fuel supply issue", "Ignition or engine-sensor fault", "Immobilizer or engine-control issue"),
        ("Avoid repeated long starting attempts.", "If you smell fuel or see smoke, stop and move away from the vehicle."),
        ("Owner’s manual", "OBD-II reader if available"),
        ("Check the indicated fuel level and note any warning messages.",
         "Record whether the engine cranks at its usual speed. Read stored codes if you already have a compatible reader."),
        ("Have a technician test fuel delivery, ignition and sensor signals.",),
        ("Does it crank normally or unusually fast?", "Are any warning lights or messages present?"),
        ("Record cranking behavior", "Note fuel level and warnings", "Arrange diagnosis if it still will not start")),
    Solution("battery", "Battery or charging warning", "Electrical", "check",
        "A charging warning can indicate a battery, alternator or electrical-system issue.",
        ("Battery deterioration", "Charging-system fault", "Connection or belt problem"),
        ("If the charging light appears while driving, pull over safely and arrange assistance.",
         "Do not touch damaged battery parts or moving belts."),
        ("Owner’s manual", "Flashlight"),
        ("Note when the warning appears and whether lights dim.",
         "With the engine off, visually inspect for obvious battery damage from a safe distance."),
        ("Request a battery and charging-system test.",),
        ("Is the warning present with the engine running?", "Has the battery recently been replaced?"),
        ("Record warning behavior", "Check for visible damage", "Request a charging-system test")),
    Solution("overheat", "Engine overheating", "Engine", "stop",
        "An overheating warning needs a safe stop and inspection before further driving.",
        ("Low coolant or a leak", "Cooling fan or thermostat fault", "Cooling-system circulation problem"),
        ("Pull over safely, switch off the engine and allow it to cool.",
         "Never open a hot cooling-system cap. Arrange a tow if overheating continues."),
        ("Owner’s manual", "Flashlight"),
        ("Once the engine is fully cool, observe the coolant reservoir level through its translucent wall.",
         "Look for visible puddles from a safe position. Do not remove a hot cap."),
        ("Have the cooling system pressure-tested and checked for faults.",),
        ("Did the temperature rise while idling or driving?", "Was there steam or a visible leak?"),
        ("Stop and cool safely", "Observe the cold reservoir level", "Arrange cooling-system inspection")),
    Solution("brakes", "Brake pedal or noise concern", "Brakes", "stop",
        "Brake symptoms can have multiple causes and need inspection before a repair decision.",
        ("Worn friction components", "Hydraulic-system issue", "Contamination or another brake fault"),
        ("If braking is reduced, the pedal sinks, or a red brake warning is on, do not drive.",
         "Park safely and arrange a tow for inspection when braking is uncertain."),
        ("Owner’s manual", "Flashlight"),
        ("While parked, note warning lights and describe when the noise or pedal change occurs.",
         "Visually check for obvious fluid on the ground without crawling under the car."),
        ("Have a technician inspect pads, rotors, hydraulic components and warning codes.",),
        ("Is stopping distance longer, or is the pedal soft?", "Does the noise happen only while braking?"),
        ("Assess braking symptoms while parked", "Record warning lights", "Arrange a brake inspection")),
    Solution("suspension", "Suspension noise or instability", "Suspension", "check",
        "Clunks, bouncing or instability can come from several suspension or steering parts.",
        ("Worn bushings or joints", "Damper wear", "Loose or damaged suspension component"),
        ("If steering feels loose or the vehicle is unstable, stop driving and arrange assistance.",
         "Do not get under a vehicle supported only by a jack."),
        ("Flashlight", "Owner’s manual"),
        ("Record whether noise occurs over bumps, while turning or during braking.",
         "From outside the parked vehicle, look for obvious uneven ride height or tire damage."),
        ("Arrange a suspension and steering inspection before replacing parts.",),
        ("Does it happen over bumps or during turns?", "Is the steering loose or the ride unstable?"),
        ("Record when noise occurs", "Observe ride height and tires", "Arrange suspension inspection")),
    Solution("tires", "Tire wear or alignment concern", "Tires", "check",
        "Pulling or uneven wear can have tire, alignment or suspension causes.",
        ("Incorrect tire pressure", "Alignment or suspension issue", "Uneven tire wear or damage"),
        ("If a tire has a bulge, exposed cords or rapid pressure loss, do not drive on it.",
         "Check pressure when tires are cold and use the vehicle placard specification."),
        ("Tire pressure gauge", "Driver-door tire placard"),
        ("Compare cold pressures with the driver-door placard.",
         "If there is no visible damage, adjust cold pressure to the placard value and recheck with the gauge.",
         "Look for uneven tread wear or visible damage while parked."),
        ("Request tire, alignment and suspension inspection if pulling or wear persists.",),
        ("Does the car pull or vibrate, and at what speed?", "Is wear on one edge or across the tread?"),
        ("Check cold tire pressures", "Inspect visible tread and sidewalls", "Arrange alignment inspection if needed")),
    Solution("warning", "Dashboard warning light", "Warning lights", "check",
        "The symbol and whether it flashes determine the next step.",
        ("A monitored system has reported a fault", "A sensor or electrical issue may be involved"),
        ("For a red oil-pressure or temperature warning, stop safely and switch off the engine.",
         "For a flashing check-engine light or a red brake warning, stop safely and seek assistance."),
        ("Owner’s manual", "OBD-II reader if available"),
        ("Identify the exact symbol in the owner’s manual.",
         "Record whether it is steady or flashing. Read stored codes if available without clearing them."),
        ("Have a technician interpret codes alongside an inspection.",),
        ("Which symbol and color is it, and is it flashing?", "Are there changes in power or temperature?"),
        ("Identify the warning symbol", "Record steady or flashing behavior", "Arrange appropriate inspection")),
    Solution("fluids", "Fluid level or leak concern", "Fluids", "check",
        "A fluid level or leak needs identification before topping up or replacing anything.",
        ("Normal consumption or an external leak", "Incorrect fluid level", "A seal, hose or reservoir issue"),
        ("Stop if the oil-pressure warning is on or braking is reduced.",
         "Avoid touching hot fluids or unknown spills."),
        ("Owner’s manual", "Flashlight"),
        ("Park on level ground and follow the manual’s cold or warm level-check procedure.",
         "Note the location and appearance of any visible puddle from outside the vehicle."),
        ("Have the leak identified and the correct fluid specification verified.",),
        ("Which fluid or warning is involved?", "Where is the puddle and when did it appear?"),
        ("Identify the fluid system", "Record visible level or leak", "Confirm the correct fluid with the manual")),
    Solution("ac", "Air conditioning not cooling", "Climate", "check",
        "Weak cooling can involve airflow, controls or the refrigerant system.",
        ("Cabin airflow restriction", "Control or compressor issue", "Refrigerant leak or low charge"),
        ("Keep clear of moving engine parts.", "Do not open refrigerant lines or attempt to vent refrigerant."),
        ("Owner’s manual",),
        ("With the vehicle safely parked, compare fan speeds and temperature settings.",
         "Check the cabin-filter service instructions in the manual and note whether airflow is weak."),
        ("Ask a qualified technician to check pressures and leaks before recharging.",),
        ("Is airflow weak, or is strong airflow warm?", "Does cooling change with engine speed?"),
        ("Record airflow and settings", "Review cabin-filter guidance", "Arrange an AC inspection if needed")),
    Solution("engine", "Engine running rough", "Engine", "check",
        "Rough running can result from different combustion, air or sensor problems.",
        ("Ignition or fuel-delivery issue", "Air intake or sensor fault", "Mechanical engine issue"),
        ("If the check-engine light flashes, the engine shakes severely, or you smell fuel, stop safely.",
         "Avoid driving when power or control is impaired."),
        ("Owner’s manual", "OBD-II reader if available"),
        ("Note whether it occurs at idle, under acceleration or when cold.",
         "Record warning lights and any stored codes without clearing them."),
        ("Arrange a diagnostic inspection to test the cause before replacing parts.",),
        ("Does it happen when cold, at idle or under load?", "Is the warning light steady or flashing?"),
        ("Record when roughness occurs", "Note warnings or codes", "Arrange a diagnostic inspection")),
)

_BY_ID = {solution.id: solution for solution in SOLUTIONS}
_PATTERNS = (
    ("overheat", r"overheat|temperature warning|engine (?:is )?too hot|steam"),
    ("brakes", r"\bbrak(?:e|es|ing)\b|soft pedal|sinking pedal"),
    ("battery", r"battery light|charging (?:light|warning|fault)|alternator|battery (?:is )?dead|battery drain|battery keeps dying"),
    ("crank-no-start", r"crank(?:s|ing)? (?:but |and )?(?:won.t|will not|doesn.t|does not) (?:start|fire)|cranks? (?:normally )?but"),
    ("no-crank", r"no.?crank|won.t turn over|will not turn over|click(?:ing)? (?:when|on) start"),
    ("starting", r"won.t start|will not start|not starting|doesn.t start|does not start"),
    ("tires", r"tire|tyre|alignment|pull(?:s|ing)? (?:left|right|to one side)|steering vibration"),
    ("suspension", r"suspension|clunk(?:ing)?|bounc(?:y|ing)|shock absorber|strut|loose steering"),
    ("warning", r"check.engine light|warning light|dashboard warning|flashing light"),
    ("fluids", r"fluid|oil leak|coolant leak|low oil|oil pressure|puddle"),
    ("ac", r"air condition(?:er|ing)|\bac\b|a/c|cabin filter"),
    ("engine", r"rough (?:idle|running)|misfir(?:e|es|ing)|engine (?:shak(?:e|es|ing)|sputter)|sputter"),
)
_RULES = tuple((key, re.compile(pattern, re.I)) for key, pattern in _PATTERNS)


def get_solution(identifier: str) -> Solution | None:
    return _BY_ID.get(identifier)


def match_solution(symptoms: str) -> Solution | None:
    """Return a broad triage card only when a symptom or system is recognizable."""
    if re.search(r"\b(schedule|appointment|booking|book|reschedule|delivery|deliveries|order|eta|price|cost|quote)\b", symptoms, re.I):
        return None
    return next((_BY_ID[key] for key, pattern in _RULES if pattern.search(symptoms)), None)


def voice_summary(solution: Solution) -> str:
    safety = solution.safety[0] if solution.urgency == "stop" else ""
    return (f"{solution.summary} {safety} {solution.diy[0]} "
            f"{solution.questions[0]} Share the make, model, year and fuel type for further inspection. "
            "I’ve opened the Custom Solution card.")
