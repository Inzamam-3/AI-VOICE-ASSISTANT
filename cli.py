"""Try the same multi-turn rule-based vehicle conversation in a terminal."""
from __future__ import annotations

import asyncio

from backend.config import allowed_origins  # Loads backend/.env before the agent starts.
from backend.tools_data import operations
from backend.voice_agent import ConversationStore


async def main() -> None:
    del allowed_origins
    conversation = ConversationStore()
    session = conversation.start()
    session_id = session["session_id"]
    print(session["message"])
    while True:
        text = input("you> ").strip()
        if text.casefold() in {"quit", "exit"}:
            return
        if any(word in text.casefold() for word in ("slot", "schedule", "appointment")):
            for day in operations()["schedule"]:
                print(f"{day['day']}: {', '.join(day['slots'])}")
            continue
        response = await conversation.reply(session_id, text)
        print(f"torque> {response['message']}")
        if response.get("solution"):
            print("Safety:", response["solution"]["safety"])
            print("Checklist:", "; ".join(response["solution"]["checklist"]))


if __name__ == "__main__":
    asyncio.run(main())
