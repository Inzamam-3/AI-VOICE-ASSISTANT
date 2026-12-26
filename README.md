# Torque Studio · Vehicle Voice Console

A Python-first vehicle help assistant with one small static page. FastAPI serves both UI and API locally. The browser provides speech recognition and speech output where supported, and its built-in local conversation keeps text chat available when the backend is offline. The Python diagnostic flow works without a provider key; OpenAI or Gemini can optionally polish grounded responses from backend-only secrets.

## Folder map

| Path | Purpose |
| --- | --- |
| `backend/main.py` | FastAPI health, session, chat, solution, operations, and WebSocket endpoints; serves the frontend. |
| `backend/config.py` | Loads backend `.env`, bind settings, and exact CORS/WebSocket origins. |
| `backend/voice_agent.py` | Session state, vehicle follow-up flow, safety advice, and optional provider call with local fallback. |
| `backend/tools_data.py` | Reads the diagnostic knowledge and sample workshop operations. |
| `backend/evaluator.py` | Small terminal check for conversation and sample data behavior. |
| `backend/requirements.txt` | Pinned runtime and test dependencies. |
| `frontend/index.html` | Static console markup. |
| `frontend/css/styles.css` | Compact viewport layout, internal transcript scroll, and three themes. |
| `frontend/js/app.js` | Browser speech, API URL settings, REST/WebSocket calls, and offline conversation. |
| `data/vehicle_kb.json` | Four-wheeler symptoms, follow-up questions, safety checks, service slots, and delivery examples. |
| `tests/test_app.py` | API, conversation, static asset, CORS, and WebSocket origin tests. |
| `cli.py` | Terminal conversation and schedule lookup. |
| `run.py` | Starts FastAPI and opens the local page. |
| `.vscode/settings.json` | Sets the Live Server root to `frontend/`. |
| `.vscode/launch.json` | F5 FastAPI debug configuration. |
| `.vscode/tasks.json` | Backend start, tests, and optional static server tasks. |
| `index.html` | Redirects a root-folder static server to the app. |
| `netlify.toml` | Publishes `frontend/` with an SPA fallback. |
| `.env.example` | Blank optional provider key and backend settings template. |
| `.gitignore` | Excludes secrets, virtual environments, caches, and local runtime files. |
| `pytest.ini` | Limits pytest discovery to the active test suite. |
| `README.md` | Setup, deployment, and architecture guide. |

## Run locally

In PowerShell at the project root:

```powershell
py -3.13 -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
if (-not (Test-Path backend/.env)) { Copy-Item .env.example backend/.env }
backend/.venv/Scripts/python.exe run.py
```

Open `http://127.0.0.1:8000`. The one FastAPI process serves the page and API. You can also start it without opening a browser:

```powershell
backend/.venv/Scripts/python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

## VS Code Go Live

Start FastAPI, open this folder in VS Code, and click **Go Live**. The frontend is at `http://127.0.0.1:5500` and calls the API at `http://127.0.0.1:8000`. Settings can test and save another API base URL on this device. WebSocket addresses are derived as `ws://` or `wss://` automatically.

Local CORS and WebSocket origins include `http://127.0.0.1:5500`, `http://localhost:5500`, and `http://127.0.0.1:8000`. Add HTTPS tunnel or Netlify origins to backend `.env` with comma-separated `ALLOWED_ORIGINS`. Microphone access requires localhost or HTTPS.

## Optional provider

Leave `OPENAI_API_KEY` and `GEMINI_API_KEY` blank for the built-in rule-based flow. To enable one provider, set its key in `backend/.env`; for Gemini also set `LLM_PROVIDER=gemini`. Keys never go in frontend code or Netlify client settings. Provider timeouts or errors use the local grounded answer.

## Verify and use the CLI

```powershell
backend/.venv/Scripts/python.exe -m pytest -q
backend/.venv/Scripts/python.exe -m backend.evaluator
backend/.venv/Scripts/python.exe cli.py
```

The tests cover `/health`, frontend serving, greeting, multi-turn diagnosis, invalid inputs, CORS, and WebSocket origin rejection with code `1008`.

## Netlify

Deploy the static UI:

```powershell
npm install --global netlify-cli
netlify login
netlify deploy --prod --dir=frontend
```

Host FastAPI separately, add the Netlify origin to the backend `ALLOWED_ORIGINS`, then save the hosted HTTPS API URL in Settings. Keep model keys in the backend host’s secret settings.
