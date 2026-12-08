$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
Push-Location $PSScriptRoot
try {
    $appPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    $fastPython = Join-Path $PSScriptRoot '.kokoro-venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $appPython)) { throw 'Run setup.ps1 first.' }
    if (-not (Test-Path -LiteralPath $fastPython)) {
        & $appPython -m venv .kokoro-venv
        if ($LASTEXITCODE) { throw 'Creating the fast speech environment failed.' }
    }
    & $fastPython -m pip install -r requirements-kokoro.lock
    if ($LASTEXITCODE) { throw 'Installing the fast speech runtime failed.' }
    & $appPython tools/download_fast_portuguese.py
    if ($LASTEXITCODE) { throw 'Downloading and verifying the fast speech models failed.' }
    & $fastPython -c "from kokoro_onnx import Kokoro; import onnxruntime; print('Fast local Portuguese runtime ready:', onnxruntime.__version__)"
    if ($LASTEXITCODE) { throw 'Fast speech runtime import check failed.' }
    Write-Host 'Select Fast local voice in an NPC Portuguese voice preset, save, then test.'
} finally { Pop-Location }
