# Torque Studio · Vehicle Voice Console

A compact car-help conversation app. FastAPI serves the page and API from one port. Connect greets the driver and starts browser speech recognition when available; typed chat and a local diagnostic conversation remain available if the API is down. An optional OpenAI or Gemini key can polish the rule-based answer, while vehicle safety guidance always has a local fallback.

## Folder map

| Path | Purpose |
| --- | --- |
| `run.py` | One-command FastAPI launcher that opens the app. |
| `backend/main.py` | Health, session, chat, preset, operations and WebSocket routes; serves `frontend/` at `/`. |
| `backend/config.py` | `.env` loading, API bind settings, and exact HTTP/WebSocket origin allowlist. |
| `backend/voice_agent.py` | Per-session vehicle conversation, follow-up questions, safe rule-based advice, and optional server-side LLM call. |
| `backend/tools_data.py` | Loads diagnostic and workshop records from the JSON knowledge file. |
| `backend/requirements.txt` | Pinned FastAPI, Uvicorn, Pydantic, HTTP, dotenv, WebSocket, and pytest packages. |
| `frontend/index.html` | Zero-build console markup. |
| `frontend/css/styles.css` | `100dvh` layout, internal transcript scroll, and three color palettes. |
| `frontend/js/app.js` | API settings, REST/WebSocket chat, local fallback, Web Speech input, and speech output. |
| `data/vehicle_kb.json` | Diagnostic terms, follow-up questions, safety notes, checklists, schedule slots, and delivery examples. |
| `tests/test_app.py` | Health, static page, multi-turn diagnosis, CORS, and WebSocket origin tests. |
| `.vscode/settings.json` | Opens `frontend/` with VS Code Live Server. |
| `.vscode/launch.json`, `.vscode/tasks.json` | FastAPI debugger and start/test tasks. |
| `netlify.toml` | Static publish folder and SPA fallback. |
| `.env.example`, `.gitignore`, `pytest.ini` | Safe optional key template, local secret exclusions, and focused test discovery. |

The new app uses the files above. Earlier LiveKit/Flask modules, launch scripts, tests, and downloaded model assets remain in this working folder for now; removing them requires a separate approval because they include potentially reusable local assets. They are not imported by the new app or its focused test suite.

## Run the whole app

From the project root, in PowerShell:

```powershell
py -3.13 -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
if (-not (Test-Path backend/.env)) { Copy-Item .env.example backend/.env }
backend/.venv/Scripts/python.exe run.py
```

The browser opens at `http://127.0.0.1:8000`. This single server hosts both the UI and API, so same-origin mode needs no CORS setup. Connect greets you immediately. If browser speech recognition is unsupported or microphone permission is unavailable, type in the conversation box.

## VS Code Go Live

Start FastAPI with the VS Code task **Start Torque Studio FastAPI** or the command above. Open the project in VS Code and click **Go Live**. The UI opens at `http://127.0.0.1:5500`; its API URL defaults to `http://127.0.0.1:8000`. Use Settings to test or save another backend URL. The browser stores it locally and derives `ws://` or `wss://` for `/ws/voice`.

Allowed local origins are `http://127.0.0.1:5500`, `http://localhost:5500`, and `http://127.0.0.1:8000`. Put public tunnel and Netlify origins in backend `.env` as a comma-separated `ALLOWED_ORIGINS` list. WebSocket origin checks happen before accepting a connection. Microphone access requires localhost or HTTPS.

## Optional language model

Copy `.env.example` to `backend/.env`. Leave keys blank for the local diagnostic flow. To use OpenAI, set `OPENAI_API_KEY`; for Gemini, set `LLM_PROVIDER=gemini` and `GEMINI_API_KEY`. Keys stay in the backend environment and are never sent to the browser. Provider timeouts and errors fall back to the local answer.

## Tests and CLI checks

```powershell
backend/.venv/Scripts/python.exe -m pytest -q
```

The tests cover `/health`, static UI serving, automatic greeting, multi-turn vehicle details, safety/checklist output, invalid input, CORS, and `1008` rejection for a disallowed WebSocket origin.

## Netlify

```powershell
npm install --global netlify-cli
netlify login
netlify deploy --prod --dir=frontend
```

Netlify hosts the static UI only. Deploy FastAPI separately, add the Netlify site origin to backend `ALLOWED_ORIGINS`, then save the HTTPS backend URL in Settings. Leave model keys in the backend host’s secret settings.
