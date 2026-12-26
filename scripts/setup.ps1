$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$python = Join-Path $backend ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if (-not $launcher) { throw "Install Python 3.13, then run setup again." }
    & $launcher.Source -3.13 -m venv (Join-Path $backend ".venv")
    if ($LASTEXITCODE -ne 0) { throw "Could not create backend/.venv." }
}
& $python -m pip install -r (Join-Path $backend "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Python dependencies could not be installed." }
if (-not (Test-Path (Join-Path $backend ".env"))) {
    Copy-Item (Join-Path $root ".env.example") (Join-Path $backend ".env")
}
Write-Host "Torque Studio is ready. Run .\run.py from the project root."
