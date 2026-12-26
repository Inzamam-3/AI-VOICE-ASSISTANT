$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Run .\scripts\setup.ps1 first." }
Push-Location $root
try {
    & $python -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw "Tests failed." }
    & $python -m backend.evaluator
    if ($LASTEXITCODE -ne 0) { throw "The local conversation check failed." }
} finally { Pop-Location }
