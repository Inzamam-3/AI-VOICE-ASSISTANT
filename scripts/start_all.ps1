$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Run .\scripts\setup.ps1 first." }
Push-Location $root
try { & $python run.py; if ($LASTEXITCODE -ne 0) { throw "Torque Studio stopped unexpectedly." } }
finally { Pop-Location }
