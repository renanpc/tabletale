$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
Push-Location $PSScriptRoot
try {
    $appPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    $qwenPython = Join-Path $PSScriptRoot '.qwen-fast-venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $appPython)) { throw 'Run setup.ps1 first.' }
    if (-not (Test-Path -LiteralPath $qwenPython)) {
        & $appPython -m venv .qwen-fast-venv
        if ($LASTEXITCODE) { throw 'Creating the Qwen speech environment failed.' }
    }
    & $qwenPython -m pip install -r requirements-qwen-fast.lock
    if ($LASTEXITCODE) { throw 'Installing the Qwen speech runtime failed. Retry setup.' }
    & $appPython tools/download_qwen_tts.py
    if ($LASTEXITCODE) { throw 'Downloading and verifying Qwen speech weights failed. Retry setup.' }
    & $qwenPython -m pip check
    if ($LASTEXITCODE) { throw 'Qwen speech dependency verification failed.' }
    & $qwenPython -c "from faster_qwen3_tts import FasterQwen3TTS; from qwen_tts import Qwen3TTSModel; import torch; print('Faster Qwen runtime ready:', torch.__version__)"
    if ($LASTEXITCODE) { throw 'Qwen speech runtime import check failed.' }
    & $appPython tools/download_qwen_tts.py --mark-ready --fast
    if ($LASTEXITCODE) { throw 'Qwen setup verification failed.' }
} finally { Pop-Location }
