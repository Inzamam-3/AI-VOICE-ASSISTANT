param([switch]$SkipModels)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$python = Join-Path $backend ".venv\Scripts\python.exe"
$oldSsl = $env:SSLKEYLOGFILE
$env:SSLKEYLOGFILE = $null
try {
    if (-not (Test-Path $python)) {
        $py = Get-Command py -ErrorAction SilentlyContinue
        if (-not $py) { throw "Install Python 3.13 with the Windows Python launcher, then run setup again." }
        & $py.Source -3.13 -m venv (Join-Path $backend ".venv")
        if ($LASTEXITCODE -ne 0) { throw "Could not create the Python environment." }
    }
    & $python -m pip install -r (Join-Path $backend "requirements.txt") --disable-pip-version-check
    if ($LASTEXITCODE -ne 0) { throw "Python dependency installation failed." }
    & $python -m pip check
    if ($LASTEXITCODE -ne 0) { throw "Python dependency validation failed." }
    if (-not (Test-Path (Join-Path $backend ".env"))) {
        Copy-Item (Join-Path $root ".env.example") (Join-Path $backend ".env")
    }
    if (-not $SkipModels) {
        $binary = Join-Path $root "bin\livekit-server.exe"
        if (-not (Test-Path $binary)) {
            New-Item -ItemType Directory -Force (Split-Path $binary) | Out-Null
            $release = Invoke-RestMethod "https://api.github.com/repos/livekit/livekit/releases/tags/v1.14.1"
            $asset = $release.assets | Where-Object { $_.name -match "windows_amd64\.zip$" } | Select-Object -First 1
            if (-not $asset) { throw "The Windows x64 LiveKit archive was not found." }
            $archive = Join-Path (Split-Path $binary) ("livekit-" + [guid]::NewGuid() + ".zip")
            try {
                Invoke-WebRequest $asset.browser_download_url -UseBasicParsing -OutFile $archive
                Add-Type -AssemblyName System.IO.Compression.FileSystem
                $zip = [System.IO.Compression.ZipFile]::OpenRead($archive)
                try {
                    $entry = $zip.GetEntry("livekit-server.exe")
                    if (-not $entry) { throw "LiveKit executable was not found in the archive." }
                    [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $binary)
                } finally { $zip.Dispose() }
            } finally { if (Test-Path $archive) { Remove-Item -LiteralPath $archive } }
        }
        $piper = Join-Path $root "models\piper"
        New-Item -ItemType Directory -Force $piper | Out-Null
        $voice = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium"
        foreach ($name in @("en_US-lessac-medium.onnx", "en_US-lessac-medium.onnx.json")) {
            $destination = Join-Path $piper $name
            if (-not (Test-Path $destination)) { Invoke-WebRequest "$voice/$name" -UseBasicParsing -OutFile $destination }
        }
        $cache = Join-Path $root "models\whisper"
        if (-not (Get-ChildItem $cache -Filter "model.bin" -Recurse -File -ErrorAction SilentlyContinue | Select-Object -First 1)) {
            Push-Location $backend
            try {
                & $python -c "from dotenv import load_dotenv; load_dotenv(); import os; from faster_whisper import WhisperModel; WhisperModel(os.getenv('WHISPER_MODEL','base.en'), device='cpu', compute_type='int8', download_root=r'..\models\whisper')"
                if ($LASTEXITCODE -ne 0) { throw "Speech model download failed." }
            } finally { Pop-Location }
        }
    }
    Write-Host "Backend setup complete. The frontend is static and needs no Node installation."
} finally { $env:SSLKEYLOGFILE = $oldSsl }
