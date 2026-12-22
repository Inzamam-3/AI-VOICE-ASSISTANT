# Service Studio

A local voice workspace for service schedules, deliveries, vehicle records, and service information. The browser connects through LiveKit. The Python worker uses Silero VAD, faster-whisper, and Piper speech synthesis. The optional chat provider classifies unclear requests. Operational answers are rendered from SQLite records and the system clock.

## Run on Windows

The existing workspace already contains the server binary and voice models. With dependencies installed, run

```powershell
cd "E:\AI voice assistant"
.\start_all.ps1
```

Open [Service Studio](http://127.0.0.1:5173) and select **Connect**. Allow microphone access when the browser requests it. The first session can take longer while the speech models load. Press Ctrl+C in the launcher to stop the services it started. Logs are under `backend/.runtime/logs`.

## Fresh setup

Install Python 3.13, Node.js 22 or newer, and an x64 Windows LiveKit server. These commands run from the project root.

```powershell
py -3.13 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm.cmd --prefix frontend ci
if (-not (Test-Path backend\.env)) { Copy-Item backend\sample.env backend\.env }
```

If `bin/livekit-server.exe` is missing, download the Windows x64 release from [LiveKit releases](https://github.com/livekit/livekit/releases). This PowerShell command installs it into `bin`.

```powershell
if (-not (Test-Path bin\livekit-server.exe)) {
    $release = Invoke-RestMethod https://api.github.com/repos/livekit/livekit/releases/latest
    $asset = $release.assets | Where-Object { $_.name -match 'windows_amd64\.zip$' } | Select-Object -First 1
    if (-not $asset) { throw "Windows x64 release archive not found." }
    $archive = Join-Path $env:TEMP ("livekit-" + [guid]::NewGuid() + ".zip")
    Invoke-WebRequest $asset.browser_download_url -OutFile $archive
    Expand-Archive -LiteralPath $archive -DestinationPath bin -Force
}
```

If the Piper model is missing, download the model and its configuration from the [Piper voice repository](https://huggingface.co/rhasspy/piper-voices/tree/main/en/en_US/lessac/medium).

```powershell
New-Item -ItemType Directory -Force models\piper | Out-Null
$voice = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium"
Invoke-WebRequest "$voice/en_US-lessac-medium.onnx" -OutFile models\piper\en_US-lessac-medium.onnx
Invoke-WebRequest "$voice/en_US-lessac-medium.onnx.json" -OutFile models\piper\en_US-lessac-medium.onnx.json
```

Whisper downloads its selected model into `models/whisper` on first use. Internet access is needed for that download if the model is not already cached.

For the default local model provider, install [Ollama](https://ollama.com/download/windows), then run

```powershell
ollama pull qwen2.5:3b
.\start_all.ps1
```

If Ollama is not already running, start `ollama serve` in another terminal before pulling. The launcher reuses an existing local service. For a different compatible provider, open **Settings**, enter its base URL and model, supply a key if required, and select **Test Connection** or **Save settings**. Use a base URL such as `https://provider.example/v1`. The endpoint must support chat completions and streaming. The classifier requests JSON in its prompt. Saved settings live in the ignored local file `backend/.runtime/connection.json`. Environment variables in `backend/.env` provide defaults when no saved settings exist. Keys are never returned by the settings API.

## Operational data

The default `VOICE_DATA_MODE=demo` seeds example records and labels answers as demo data. For real records, set `VOICE_DATA_MODE=live` and set `VOICE_DB_PATH` to a separate SQLite file. Live mode creates empty tables and never seeds examples. Existing demo files are not converted into live records.

An external integration must populate and refresh the database. The schema is defined in `backend/db_driver.py`.

- Publish available capacity in `slot_inventory` with `slot_date` as `YYYY-MM-DD`, `slot_time` as `HH:MM AM/PM`, a bay name, a positive `duration_minutes`, and `enabled=1`. Unpublished slots are never reported as open. Services use the matching bay name or `Any` as `bay_type`. Booking checks duration, bay compatibility, and existing appointments.
- Store delivery status and an offset-aware ISO 8601 `eta_iso` in `deliveries`, along with `tracking_updated_at`. A past recorded ETA is identified as potentially stale. Missing or ambiguous records prompt for clarification.
- Dates and schedule slots use the server's local time zone. Publish same-day availability windows that do not cross midnight. The app has no direct carrier feed.

Booking, rescheduling, cancellation, and vehicle creation require a separate confirmation. The operations drawer refreshes its data while open.

## Verification

```powershell
Push-Location backend
try {
    .\.venv\Scripts\python.exe -m unittest discover -s tests -v
    .\.venv\Scripts\python.exe tests\e2e_local.py
    .\.venv\Scripts\python.exe bench_voice.py
} finally { Pop-Location }
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend run test:render
npm.cmd --prefix frontend run build
```

The media smoke test starts its own temporary local services and requires the bundled LiveKit binary and speech models. The benchmark reports synthesis and recognition time for synthetic speech. For a browser check

1. Select **Connect** once. Check the connection pill, microphone prompt, and listening state. In **Settings**, **Test Connection** should report success for a valid provider.
2. Enter an invalid key and test again. A provider rejection should show a readable message and return HTTP 401 or 403. Invalid settings return 400.
3. Ask about tomorrow's slots and track `ORD-1001` in demo mode. Ask for an unknown order and speak unclearly to check the clarification behavior.
4. Interrupt speech, mute and unmute, then disconnect and reconnect. Check the transcript and the operations drawer at narrow and wide window sizes.
5. Inspect the rendered page and API responses. They should contain no media attribution or video timecodes. Operational dates, clock times, and delivery ETAs remain visible because they are part of the requested records.

## Connection audit

The original token route queried the media server to generate a room name and allowed connection exceptions to escape. It also returned an unstructured token while the interface treated every response as a token. Room creation now uses a unique identifier and returns structured responses. Provider checks and the worker use the same compatible chat endpoint, model, and key. Credential errors and service failures have distinct status messages. Microphone permission, token creation, and checks start together, and the session retries transient drops.

The original interface required a name dialog and depended on source-oriented UI elements. The new workspace has a single connect action and sends only session events and operational records to the browser. Speech recognition can still mishear input. Confidence checks, clarification, and record-based responses reduce the risk of unsupported claims.
