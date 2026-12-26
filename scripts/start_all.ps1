param([switch]$NoBrowser, [switch]$SkipSetup)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$python = Join-Path $backend ".venv\Scripts\python.exe"
$runtime = Join-Path $backend ".runtime"
$services = [System.Collections.Generic.List[System.Diagnostics.Process]]::new()
$names = @("SSLKEYLOGFILE", "FLASK_HOST", "FLASK_PORT", "API_PORT", "LIVEKIT_URL", "ALLOWED_ORIGINS", "PYTHONUNBUFFERED", "OLLAMA_MODELS")
$original = @{}
foreach ($name in $names) { $original[$name] = [Environment]::GetEnvironmentVariable($name, "Process") }
$env:SSLKEYLOGFILE = $null
$config = $null

function Start-WorkspaceService {
    param([string]$Name, [string]$File, [string[]]$Arguments, [string]$Directory)
    $process = Start-Process -FilePath $File -ArgumentList $Arguments -WorkingDirectory $Directory `
        -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logDir "$Name.out.log") `
        -RedirectStandardError (Join-Path $logDir "$Name.err.log")
    $services.Add($process)
    return $process
}

function Test-WorkspaceReady {
    param([string]$Url, [int]$Seconds = 30, [switch]$Post)
    $arguments = @((Join-Path $backend "wait_ready.py"), $Url, "--timeout", "$Seconds")
    if ($Post) { $arguments += "--post" }
    & $python @arguments
    return $LASTEXITCODE -eq 0
}

try {
    $ready = (Test-Path $python) -and (Test-Path (Join-Path $frontend "index.html")) `
        -and (Test-Path (Join-Path $root "bin\livekit-server.exe")) `
        -and (Test-Path (Join-Path $root "models\piper\en_US-lessac-medium.onnx")) `
        -and (Test-Path (Join-Path $root "models\piper\en_US-lessac-medium.onnx.json"))
    if ($ready) {
        $ready = [bool](Get-ChildItem (Join-Path $root "models\whisper") -Filter "model.bin" -Recurse -File -ErrorAction SilentlyContinue | Select-Object -First 1)
    }
    if ($ready) {
        & $python -c "import fastapi, uvicorn, flask, httpx, livekit.agents, faster_whisper, piper_tts" 2>$null
        $ready = $LASTEXITCODE -eq 0
    }
    if (-not $ready) {
        if ($SkipSetup) { throw "Dependencies are missing. Run .\scripts\setup.ps1 first." }
        & (Join-Path $PSScriptRoot "setup.ps1")
    }
    New-Item -ItemType Directory -Path $runtime -Force | Out-Null
    $logDir = Join-Path $runtime ("logs\launch-" + (Get-Date -Format "yyyyMMdd-HHmmss-fff"))
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    Push-Location $backend
    try {
        $planJson = & $python launch_plan.py
        if ($LASTEXITCODE -ne 0) { throw "Could not prepare the local launch." }
        $plan = $planJson | ConvertFrom-Json
    } finally { Pop-Location }
    $config = $plan.livekit_config
    $env:FLASK_HOST = "127.0.0.1"
    $env:API_PORT = "$($plan.api_port)"
    $env:FLASK_PORT = "$($plan.api_port)"
    $env:LIVEKIT_URL = $plan.livekit_url
    $env:ALLOWED_ORIGINS = "http://127.0.0.1:$($plan.web_port),http://localhost:$($plan.web_port),http://127.0.0.1:5500,http://localhost:5500"
    $env:PYTHONUNBUFFERED = "1"
    if ($plan.ollama_needed -and -not (Get-Process -Name ollama -ErrorAction SilentlyContinue)) {
        $ollama = Get-Command ollama -ErrorAction SilentlyContinue
        if ($ollama) {
            $localModels = Join-Path $root "models\ollama"
            if (-not $env:OLLAMA_MODELS -and (Test-Path (Join-Path $localModels "manifests"))) { $env:OLLAMA_MODELS = $localModels }
            $null = Start-WorkspaceService "ollama" $ollama.Source @("serve") $root
        }
        else { Write-Warning "Ollama is unavailable. Guided vehicle checks still work locally." }
    }
    $livekitProcess = $null
    if ($config) {
        $livekit = Join-Path $root "bin\livekit-server.exe"
        $livekitProcess = Start-WorkspaceService "livekit" $livekit @("--dev", "--bind", "127.0.0.1", "--config", ('"' + $config + '"')) $root
    }
    $api = Start-WorkspaceService "api" $python @("-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "$($plan.api_port)") $backend
    $agent = Start-WorkspaceService "agent" $python @("voice_agent.py", "start") $backend
    $web = Start-WorkspaceService "web" $python @("-m", "http.server", "$($plan.web_port)", "--bind", "127.0.0.1", "--directory", ('"' + $frontend + '"')) $root
    $url = "http://127.0.0.1:$($plan.web_port)/?api=http://127.0.0.1:$($plan.api_port)"
    $apiUrl = "http://127.0.0.1:$($plan.api_port)"
    if (-not (Test-WorkspaceReady "$apiUrl/health")) { throw "The API did not start. See $logDir." }
    if (-not (Test-WorkspaceReady $url)) { throw "The web app did not start. See $logDir." }
    if (-not (Test-WorkspaceReady "$apiUrl/session/check" 15 -Post)) {
        throw "The voice service did not start. See $logDir."
    }
    $registered = $false
    $deadline = (Get-Date).AddSeconds(120)
    while ((Get-Date) -lt $deadline -and -not $agent.HasExited) {
        $logs = @("agent.out.log", "agent.err.log") | ForEach-Object {
            Get-Content (Join-Path $logDir $_) -Raw -ErrorAction SilentlyContinue
        }
        $workerLogs = $logs -join " "
        if ($workerLogs -match "registered worker" -and (-not $plan.warm_worker -or $workerLogs -match "job runner initialized")) {
            $registered = $true; break
        }
        Start-Sleep -Milliseconds 700
    }
    if (-not $registered) { throw "The voice worker did not register. See $logDir." }
    Write-Host "Torque Studio is ready at $url" -ForegroundColor Green
    Write-Host "Logs: $logDir. Press Ctrl+C to stop services started by this launcher."
    if (-not $NoBrowser) { Start-Process $url }
    while ($true) {
        if ($api.HasExited -or $web.HasExited -or $agent.HasExited -or ($livekitProcess -and $livekitProcess.HasExited)) {
            throw "A required service stopped. See $logDir."
        }
        Start-Sleep -Seconds 2
    }
} finally {
    foreach ($service in $services) {
        if (-not $service.HasExited) {
            & (Join-Path $env:SystemRoot "System32\taskkill.exe") /PID $service.Id /T /F 2>$null | Out-Null
        }
    }
    if ($config) {
        $resolved = [System.IO.Path]::GetFullPath($config)
        $runtimePath = [System.IO.Path]::GetFullPath($runtime) + [System.IO.Path]::DirectorySeparatorChar
        if ($resolved.StartsWith($runtimePath) -and (Split-Path $resolved -Leaf) -match '^launch-[a-f0-9]{32}\.yaml$' -and (Test-Path $resolved)) {
            Remove-Item -LiteralPath $resolved
        }
    }
    foreach ($name in $names) { [Environment]::SetEnvironmentVariable($name, $original[$name], "Process") }
}
