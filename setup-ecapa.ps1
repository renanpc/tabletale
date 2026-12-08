$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath '.ecapa-venv/Scripts/python.exe')) {
        & .venv/Scripts/python.exe -m venv .ecapa-venv
        if ($LASTEXITCODE) { throw 'Creating the isolated ECAPA runtime failed.' }
    }
    & .ecapa-venv/Scripts/python.exe -m pip install --no-deps --extra-index-url https://download.pytorch.org/whl/cpu -r requirements-ecapa.lock
    if ($LASTEXITCODE) { throw 'Installing the pinned CPU ECAPA runtime failed.' }
    & .ecapa-venv/Scripts/python.exe -m pip check
    if ($LASTEXITCODE) { throw 'The ECAPA runtime has incompatible dependencies.' }
    & .venv/Scripts/python.exe tools/download_ecapa.py
    if ($LASTEXITCODE) { throw 'The ECAPA checkpoint could not be verified.' }
    Write-Host 'Local ECAPA recognition is installed. Select it in Players; saved enrollment audio can be reused.'
} finally { Pop-Location }
