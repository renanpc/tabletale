$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
Push-Location $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
        & python -m venv .venv
        if ($LASTEXITCODE) { throw "Creating Python environment failed." }
    }
    $pythonPath = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
    & $pythonPath -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 'Python 3.12 is required for the tested foundation environment.')"
    if ($LASTEXITCODE) { throw "Use Python 3.12 to create this project's virtual environment." }
    if (Test-Path -LiteralPath "requirements.lock") {
        & $pythonPath -m pip install -r requirements.lock
    } else {
        & $pythonPath -m pip install -e ".[dev]"
    }
    if ($LASTEXITCODE) { throw "Installing backend dependencies failed." }
    & $pythonPath -m pip install --no-deps --no-build-isolation -e .
    if ($LASTEXITCODE) { throw "Installing application failed." }
    Push-Location frontend
    try {
        & npm.cmd ci
        if ($LASTEXITCODE) { throw "Installing frontend dependencies failed." }
        & npm.cmd run build
        if ($LASTEXITCODE) { throw "Frontend build failed." }
    } finally { Pop-Location }
    if (-not (Test-Path -LiteralPath settings.toml)) {
        Copy-Item -LiteralPath settings.example.toml -Destination settings.toml
    }
    Write-Host "Ready. Run .\run.ps1 (port 3002). No GPU models were installed or loaded."
} finally { Pop-Location }

