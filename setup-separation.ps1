$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path -LiteralPath '.separation-venv/Scripts/python.exe')) {
    py -3.12 -m venv .separation-venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the isolated Python 3.12 runtime.' }
}
& .separation-venv/Scripts/python.exe -m pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements-separation.lock
if ($LASTEXITCODE -ne 0) { throw 'Local overlap recovery dependencies could not be installed.' }
& .separation-venv/Scripts/python.exe tools/download_separation.py
if ($LASTEXITCODE -ne 0) { throw 'Local overlap recovery weights could not be verified.' }
