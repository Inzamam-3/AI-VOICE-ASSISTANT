param([string]$BaseUrl = "http://127.0.0.1:8000")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) { throw "Run .\scripts\setup.ps1 first." }

Push-Location $root
try { & $python -m pytest -q; if ($LASTEXITCODE -ne 0) { throw "Python tests failed." } }
finally { Pop-Location }

$checks = @(
    @{ Path = "/health"; Method = "GET" },
    @{ Path = "/solutions"; Method = "GET" },
    @{ Path = "/ops"; Method = "GET" },
    @{ Path = "/session"; Method = "GET" },
    @{ Path = "/chat"; Method = "POST"; Body = '{"text":"what slots are open tomorrow?"}' },
    @{ Path = "/diagnostics/presets"; Method = "GET" },
    @{ Path = "/diagnostics/assess"; Method = "POST"; Body = '{"symptoms":"starter clicks"}' },
    @{ Path = "/context"; Method = "GET" },
    @{ Path = "/connection"; Method = "GET" },
    @{ Path = "/connection/test"; Method = "POST"; Body = '{}' },
    @{ Path = "/session/check"; Method = "POST"; Body = '{}' },
    @{ Path = "/getToken"; Method = "GET" }
)
foreach ($check in $checks) {
    $requestArgs = @{ Uri = ($BaseUrl.TrimEnd('/') + $check.Path); Method = $check.Method; ErrorAction = "Stop" }
    if ($check.ContainsKey("Body")) { $requestArgs.ContentType = "application/json"; $requestArgs.Body = $check.Body }
    $response = Invoke-RestMethod @requestArgs
    Write-Host "$($check.Method) $($check.Path) OK"
}
Write-Host "Backend checks and endpoint smoke checks passed."
