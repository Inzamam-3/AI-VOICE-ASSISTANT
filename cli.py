"""Pure Python workshop helper for quick checks without a browser."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))

from tools_data import assess, operations  # noqa: E402


def main() -> None:
    print("Torque Studio terminal helper. Enter a symptom or 'schedule'. Type 'quit' to exit.")
    while True:
        question = input("torque> ").strip()
        if question.casefold() in {"quit", "exit"}:
            return
        if not question:
            continue
        if any(word in question.casefold() for word in ("schedule", "slot", "tomorrow")):
            for day in operations()["schedule"]:
                print(f"{day['date']}: {', '.join(day['slots']) or 'no open slots'}")
            continue
        result = assess(question)
        solution = result["solution"]
        if solution:
            print(f"{solution['title']}: {solution['summary']}")
            print("Safety:", "; ".join(solution["safety"]))
            print("Tools:", ", ".join(solution["tools"]))
        else:
            print(result["message"])


if __name__ == "__main__":
    main()
