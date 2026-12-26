# Torque Studio — AI Vehicle Voice Assistant

A clean, lightweight voice and text assistant for basic four-wheeler troubleshooting. Connect via microphone or type a message, tell the assistant your car model and symptom, answer 2 quick follow-up questions, and get a plain-English likely cause, safety warning, and step-by-step checklist.

---

## Tech Stack (Frontend vs. Backend)

### Frontend (`frontend/`)
Built with zero frameworks and no build step so it loads instantly and stays easy to read:
- **HTML5 (`frontend/index.html`)** — Single-screen, zero-scroll voice console and Custom Solution drawer.
- **CSS3 (`frontend/css/styles.css`)** — Responsive layout with 3 selectable color themes.
- **Vanilla JavaScript (`frontend/js/app.js`)** — Connects to the FastAPI backend via Fetch API and handles live voice input/output.
- **Web Speech API & MediaDevices** — Browser speech-to-text (`SpeechRecognition`), text-to-speech (`speechSynthesis`), and noise-suppressed mic capture (`getUserMedia`).

### Backend (`backend/`)
Python-first REST API that powers the conversation flow and serves the frontend from one local origin:
- **Python 3.10+ & FastAPI (`backend/main.py`)** — Serves the web UI and exposes `/health`, `/session/start`, `/chat`, and `/ops`.
- **Uvicorn (`run.py`)** — Lightweight ASGI server for one-command local startup.
- **Pydantic & python-dotenv (`backend/config.py`)** — Request validation and safe `.env` configuration.
- **Conversational Diagnostic Engine (`backend/voice_agent.py`)** — Stateful multi-turn Q&A engine with optional OpenAI/Gemini LLM support and a built-in Python fallback (works out of the box with no API key).
- **Tools & Data (`backend/tools_data.py`, `data/vehicle_kb.json`)** — Generates structured Custom Solution checklists and checks sample service slot availability.

---

## Project Structure

```text
AI-VOICE-ASSISTANT/
├── backend/                  # Backend integration & AI logic (Python / FastAPI)
│   ├── main.py               # API routes + serves the frontend at http://127.0.0.1:8000
│   ├── config.py             # Environment variables and CORS settings
│   ├── voice_agent.py        # Multi-turn Q&A state machine + optional LLM fallback
│   ├── tools_data.py         # Custom Solution checklist & service slot helper
│   └── requirements.txt      # Minimal Python dependencies
├── frontend/                 # Static web UI (HTML / CSS / Vanilla JS)
│   ├── index.html            # Main voice console layout
│   ├── css/styles.css        # Compact zero-scroll styles & 3 color themes
│   └── js/app.js             # Voice recognition, TTS playback, and API calls
├── data/
│   └── vehicle_kb.json       # Common 4-wheeler issues, follow-up questions & sample slots
├── tests/
│   └── test_app.py           # Automated pytest conversation & API tests
├── run.py                    # One-command launcher for backend + frontend
├── cli.py                    # Optional terminal-only chat mode
├── netlify.toml              # Static frontend deployment config for Netlify
├── .env.example              # Optional API key template (never commit real keys)
└── README.md                 # Project documentation
```

---

## How It Works

1. **Connect:** Click **Connect** — the assistant greets you aloud and asks for your car make/model and problem.
2. **Guided Q&A:** It asks 1–2 short follow-up questions tailored to the symptom (e.g., soft brakes, car won't start, overheating, AC, noises).
3. **Diagnosis & Safety Check:** It explains the likely cause in plain language and states whether it is safe to drive or needs immediate attention.
4. **Custom Solution Card:** Opens a clean checklist (likely cause, safety level, DIY vs. Mechanic tag, and immediate checks) and lets you check open service slots.

---

## Quick Start (Local)

### 1. Clone the repository
```bash
git clone https://github.com/Inzamam-3/AI-VOICE-ASSISTANT.git
cd AI-VOICE-ASSISTANT
```

### 2. Create a virtual environment & install dependencies
```bash
python -m venv .venv
# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r backend/requirements.txt
```

### 3. (Optional) Add an LLM API key
The assistant works out of the box using its built-in Python diagnostic engine. To enable LLM responses, copy `.env.example` to `.env` and add your key:
```bash
cp .env.example .env
```

### 4. Run the app
```bash
python run.py
```
Open **`[http://127.0.0.1:8000](http://127.0.0.1:8000)`** in **Google Chrome** or **Microsoft Edge** (recommended for Web Speech API microphone support).

---

## Terminal Mode & Tests

- **Run in terminal (no browser needed):**
  ```bash
  python cli.py
  ```
- **Run automated tests:**
  ```bash
  pytest -v tests/test_app.py
  ```

---

## Notes on Deployment
- **VS Code Go Live:** Keep `python run.py` running in your terminal if opening `frontend/index.html` on port `5500`.
- **Netlify (Static Frontend):** `netlify.toml` publishes `frontend/`. To connect a live Netlify frontend to a hosted FastAPI backend, paste your HTTPS backend URL inside the **Settings** menu.
