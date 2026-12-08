param([switch]$NoBrowser)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
Push-Location $PSScriptRoot
try {
    $pythonPath = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $pythonPath)) { throw "Run setup.ps1 first." }
    if (-not (Test-Path -LiteralPath "frontend\dist\index.html")) { throw "Run setup.ps1 to build the frontend." }
    $portText = & $pythonPath -c "from rpg_platform.config import Settings; print(Settings.load().port)"
    if ($LASTEXITCODE) { throw "Invalid configuration." }
    $portNumber = [int]$portText
    $launchArgs = @('-m', 'rpg_platform.launcher', 'start')
    if ($NoBrowser) { $launchArgs += '--no-browser' }
    & $pythonPath @launchArgs
    if ($LASTEXITCODE) { throw "Managed launch failed. See the message and data/logs/launcher-output.log." }
} finally { Pop-Location }

