"""Internal application notes used for grounded explanations."""

NOTES = {
    "architecture": "The browser sends microphone audio through LiveKit. The worker transcribes it, checks local records, and streams synthesized speech back.",
    "frontend": "The React interface shows the voice stage, conversation, and operational records. LiveKit carries audio and session events.",
    "backend": "The Python worker handles speech and responses. A local HTTP service creates sessions and reads operational records.",
    "database": "The application stores services, appointments, vehicles, and delivery records in SQLite.",
    "tools": "Operational lookups read the local database. Changes require a separate confirmation.",
    "testing": "Use a typed question to check record lookup, then connect the microphone to check speech and interruptions.",
}


def explain(text: str) -> str:
    query = text.lower()
    for topic, answer in NOTES.items():
        if topic in query:
            return answer
    return "Which part of the application would you like me to explain?"
