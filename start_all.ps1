$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$python = Join-Path $backend ".venv\Scripts\python.exe"
$livekit = Join-Path $root "bin\livekit-server.exe"
$npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
if (-not (Test-Path $python) -or -not (Test-Path $livekit) -or -not $npm) {
    throw "Install the Python environment, LiveKit server, and Node.js first. See README.md."
}
if (-not (Test-Path (Join-Path $backend ".env")) -or -not (Test-Path (Join-Path $frontend "node_modules"))) {
    throw "Create backend/.env and install frontend dependencies first. See README.md."
}

$logDir = Join-Path $backend (".runtime\logs\" + (Get-Date -Format "yyyyMMdd-HHmmss-fff"))
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$services = [System.Collections.Generic.List[System.Diagnostics.Process]]::new()
$oldOllamaModels = $env:OLLAMA_MODELS
$oldSslKeyLogFile = $env:SSLKEYLOGFILE
$env:SSLKEYLOGFILE = $null

function Start-WorkspaceService {
    param([string]$Name, [string]$File, [string[]]$Arguments, [string]$Directory)
    $process = Start-Process -FilePath $File -ArgumentList $Arguments -WorkingDirectory $Directory `
        -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logDir "$Name.out.log") `
        -RedirectStandardError (Join-Path $logDir "$Name.err.log")
    $services.Add($process)
    Write-Host "Started $Name."
}

function Test-LocalService {
    param([string]$Url)
    try {
        $request = [System.Net.HttpWebRequest]::Create($Url)
        $request.Proxy = $null
        $request.Timeout = 2000
        $response = $request.GetResponse()
        $response.Close()
        return $true
    } catch { return $false }
}

try {
    Push-Location $backend
    try {
        $providerUrl = & $python -c "from dotenv import load_dotenv; load_dotenv(); from connection import load_config; print(load_config().base_url)"
        if ($LASTEXITCODE -ne 0) { throw "Could not load provider settings." }
    } finally { Pop-Location }
    $provider = [Uri]$providerUrl
    if ($provider.Host -in @("127.0.0.1", "localhost") -and $provider.Port -eq 11434 -and
        -not (Test-LocalService "http://127.0.0.1:11434/api/tags")) {
        $ollama = Get-Command ollama -ErrorAction SilentlyContinue
        if (Get-Process -Name ollama -ErrorAction SilentlyContinue) {
            Write-Host "Ollama is already running or starting."
        } elseif ($ollama) {
            $env:OLLAMA_MODELS = Join-Path $root "models\ollama"
            Start-WorkspaceService "ollama" $ollama.Source @("serve") $root
        } else {
            Write-Warning "Ollama was not found. Start it separately or configure another provider."
        }
    }
    if (-not (Test-LocalService "http://127.0.0.1:7880")) {
        Start-WorkspaceService "livekit" $livekit @("--dev", "--bind", "127.0.0.1") $root
    } else {
        Write-Host "Using the running local voice service."
    }
    Start-WorkspaceService "api" $python @("server.py") $backend
    Start-WorkspaceService "agent" $python @("agent.py", "start") $backend
    Write-Host "Open http://127.0.0.1:5173. Press Ctrl+C to stop. Logs are in $logDir."
    Push-Location $frontend
    try { & $npm.Source run dev -- --host 127.0.0.1 --port 5173 --strictPort }
    finally { Pop-Location }
} finally {
    foreach ($service in $services) {
        if (-not $service.HasExited) {
            & (Join-Path $env:SystemRoot "System32\taskkill.exe") /PID $service.Id /T /F 2>$null | Out-Null
        }
    }
    $env:OLLAMA_MODELS = $oldOllamaModels
    $env:SSLKEYLOGFILE = $oldSslKeyLogFile
}
