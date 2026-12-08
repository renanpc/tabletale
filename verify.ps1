$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    & .\.venv\Scripts\python.exe -m pytest -q
    if ($LASTEXITCODE) { throw "Backend checks failed." }
    Push-Location frontend
    try {
        & npm.cmd test
        if ($LASTEXITCODE) { throw "Frontend checks failed." }
        & npm.cmd run build
        if ($LASTEXITCODE) { throw "Frontend build failed." }
    } finally { Pop-Location }
} finally { Pop-Location }

