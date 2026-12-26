# Torque Studio · Vehicle Voice Console

Torque Studio combines a zero-build browser client with a Python FastAPI entry point and a local LiveKit voice worker. The console supports streaming vehicle conversations, transcript review, interrupt controls, diagnostic guidance, and schedule/delivery lookup. No client-side API key is required.

## Folder map

| Path | Purpose |
| --- | --- |
| `backend/main.py` | FastAPI app, health/session/chat/solutions/ops routes, explicit WebSocket origin check, and compatibility mount for the existing JSON API. |
| `backend/config.py` | `.env` loading and exact HTTP/WebSocket origin allowlist. |
| `backend/voice_agent.py` | LiveKit voice worker, speech recognition, response generation, speech synthesis, and interruption. |
| `backend/tools_data.py` | Diagnostic preset matching and schedule/delivery lookup. |
| `backend/evaluator.py` | Lightweight local grounding, fallback, and latency check. |
| `backend/server.py` | Existing JSON handlers for provider settings, diagnostics, operational data, and LiveKit tokens. |
| `backend/connection.py` | Provider input validation, key storage, provider test, and safe error mapping. |
| `backend/db_driver.py`, `diagnostics.py`, `grounding.py`, `grounded_llm.py`, `knowledge.py` | SQLite records, vehicle presets, and grounded response helpers. |
| `backend/local_plugins.py`, `speech_policy.py`, `turn_tasks.py`, `runtime_config.py`, `launch_plan.py`, `wait_ready.py` | Speech adapters, turn policy/cancellation, service names, port planning, and startup checks. |
| `backend/requirements.txt` | Pinned Python API, voice, data, and test dependencies. |
| `backend/tests/` | Existing voice, grounding, provider, and launch regression tests. |
| `frontend/index.html` | Static entry page. Relative CSS and JS URLs work from Live Server and Netlify. |
| `frontend/css/styles.css` | Compact viewport layout, transcript scrolling, drawer styles, and theme tokens. |
| `frontend/js/app.js` | Static browser console bundle and API settings UI. |
| `frontend/js/bootstrap.js`, `theme.js` | API URL pre-warm/offline feedback, compact overlays, synced status labels, and saved palette selection. |
| `frontend/js/SessionRoom-*.js`, `livekit-client*.js`, `noise-processor*.js` | Local browser transport and audio worklet chunks required for streaming voice. |
| `frontend/assets/` | Optional static images and icons. |
| `data/sample_ops.json` | Readable example schedule, delivery, and diagnostic coverage data. |
| `tests/test_torque.py` | FastAPI health, HTTP CORS, WebSocket origin, route, and fallback tests. |
| `cli.py` | Terminal diagnostic and schedule helper. |
| `.vscode/settings.json` | Live Server root set to `/frontend`. |
| `.vscode/launch.json`, `.vscode/tasks.json` | F5 FastAPI debugger and one-click API/test/static-server tasks. |
| `scripts/setup.ps1`, `scripts/start_all.ps1`, `scripts/verify.ps1` | Windows setup, local stack launcher, and test/endpoint verifier. |
| `index.html` | Root redirect fallback to `frontend/index.html`. |
| `netlify.toml` | Publishes `frontend/` and enables SPA fallback. |
| `.env.example`, `.gitignore`, `pytest.ini` | Safe configuration template, local-secret exclusions, and test discovery. |
| `.gitattributes` | Marks the checked-in static bundle as generated/vendor output so GitHub language statistics reflect maintained Python sources. |
| `bin/`, `models/` | Local LiveKit and speech model downloads used by setup; ignored by Git. |

The API uses FastAPI on port `8000`. `a2wsgi` mounts the existing Flask route module for backwards compatibility with the browser voice client and provider settings. LiveKit transports audio directly between the browser and LiveKit; `/ws/voice` is a small origin-checked readiness handshake and does not carry audio. Token, provider-test, session, and chat routes have a small per-process request limit and return a JSON `429` when busy.

## Local setup and run

PowerShell from the project root:

```powershell
if (-not (Test-Path .\backend\.env)) { Copy-Item .env.example backend/.env }
.\scripts\setup.ps1
.\scripts\start_all.ps1
```

`setup.ps1` creates `backend/.venv`, installs the pinned Python requirements, and downloads local LiveKit/speech assets when missing. Full voice startup needs the local media service and speech models. For API-only development, start FastAPI directly:

```powershell
.\backend\.venv\Scripts\python.exe -m uvicorn main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

Then open the project in VS Code and click **Go Live**. `.vscode/settings.json` serves `frontend/` at `http://127.0.0.1:5500/`. The page pre-warms `GET /health`; if it fails, it displays the backend URL and points to Settings. In Settings, edit **Backend/API base URL**, choose **Test Connection**, then save. The value is stored in `localStorage` as `torque-api-base-url`. API calls use that absolute origin and never fall back to port 5500.

Run the terminal helper and evaluator:

```powershell
.\backend\.venv\Scripts\python.exe cli.py
.\backend\.venv\Scripts\python.exe backend/evaluator.py
```

## Tests and endpoint verification

```powershell
.\backend\.venv\Scripts\python.exe -m pytest -q
.\scripts\verify.ps1 -BaseUrl http://127.0.0.1:8000
```

The suite checks health, presets, records, invalid input, safe local fallback, CORS, rate limits, static asset paths, and WebSocket behavior. A disallowed WebSocket origin is closed with code `1008` before acceptance. The endpoint verifier checks `/health`, `/solutions`, `/ops`, `/session`, `/chat`, the compatibility diagnostics/provider routes, and voice readiness. Provider and LiveKit checks need those services to be running.

## Online tunnel and CORS

Microphone access requires localhost or HTTPS. For VS Code Port Forwarding or Dev Tunnels, forward the FastAPI port `8000` and, for the full voice flow, the LiveKit signaling/media ports as well. Keep the forwarded port private unless you intend to share it. Add the exact public frontend and tunnel origins to `ALLOWED_ORIGINS` in `backend/.env`, comma-separated. The app allows the explicit local origins `http://127.0.0.1:5500`, `http://localhost:5500`, and `http://127.0.0.1:8000`; it does not use wildcard origins. WebSocket `/ws/voice` checks the `Origin` header itself because browser CORS middleware does not police WebSocket handshakes.

For production, host the FastAPI service and LiveKit worker separately from Netlify, expose HTTPS/WSS endpoints, and put provider/LiveKit secrets only in the backend host's secret settings. The static UI's backend URL is public configuration, not a secret. Netlify does not inject its `.env` file into browser code.

## Netlify deployment

From the repository root:

```powershell
npm install --global netlify-cli
netlify login
netlify deploy --prod --dir=frontend
```

No frontend build is needed. After deployment, add the Netlify site origin to the backend `ALLOWED_ORIGINS`, then enter the public HTTPS backend origin in the UI's Backend/API URL setting. Netlify serves the frontend only; it does not run FastAPI, LiveKit, or the speech worker.

## Interview notes

| Question | Short answer |
| --- | --- |
| Why use FastAPI and a WSGI mount? | FastAPI owns the API listener, health route, CORS, and WebSocket policy. The mount keeps the already-tested provider/diagnostic routes available while the voice client is migrated incrementally. |
| How are 500s handled? | Input and provider failures become structured 400/401/403/429 or gateway errors. FastAPI's final handler returns a generic 502 without exposing credentials or stack details. |
| How is voice latency reduced? | The browser captures processed audio, the LiveKit worker keeps speech models warm, STT uses streaming windows, local matches skip model classification, and interruption cancels pending turns. |
| How is barge-in implemented? | Browser speech is published over LiveKit; the worker listens for new speech, interrupts current synthesis, and cancels stale turn tasks. |
| How are browser origins protected? | HTTP uses an explicit CORS allowlist. `/ws/voice` checks the exact `Origin` before `accept()` and closes disallowed clients with policy code 1008. |
| How do Live Server and Netlify connect? | Both serve the same relative static files. The client reads one saved absolute API origin, pre-warms health, and reports a useful offline message. |

## Review checklist

- Open at `http://127.0.0.1:5500/`; confirm the outer page has no scrollbar at desktop and mobile sizes and the transcript list scrolls internally.
- Stop FastAPI and confirm both status badges report the same offline state and the toast shows the configured backend URL. Restart it and confirm `GET /health` returns 200.
- Run `python -m pytest -q`; confirm the disallowed `/ws/voice` origin closes with `1008` and the allowed local origin receives the ready event.
- In a noisy room, try “alternator”, “starter”, “relay”, “coolant”, “misfire”, “caliper”, “OBD”, “alignment”, and “suspension”; check transcript review and interrupt active speech.
- Search the checked-in source and built frontend for prohibited media-origin strings; the scan should return no matches. Check `git status` and ensure local `.env`, virtual environments, model downloads, and API credentials are ignored.

Run the checks before sharing:

```powershell
git status --short
git diff --check
git diff --cached --check
.\backend\.venv\Scripts\python.exe -m pytest -q
```

## Safety and data

Diagnostic guidance is general triage, not a confirmed fault. Stop driving if braking, steering, or temperature appears unsafe; leave high-voltage work to qualified technicians. Demo schedule and ETA data are illustrative. Live records require an external integration and a separately configured database.
