param([switch]$DownloadModels)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
Push-Location $PSScriptRoot
try {
    $speechPython = Join-Path $PSScriptRoot ".speech-venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $speechPython)) {
        & python -m venv .speech-venv
        if ($LASTEXITCODE) { throw "Creating speech environment failed." }
    }
    & $speechPython -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 'Use Python 3.12 for the tested speech runtime.')"
    if ($LASTEXITCODE) { throw "Python 3.12 is required." }
    & $speechPython -m pip install --no-deps --index-url https://download.pytorch.org/whl/cu130 "torch==2.9.1+cu130" "torchaudio==2.9.1+cu130"
    if ($LASTEXITCODE) { throw "Installing CUDA PyTorch failed." }
    & $speechPython -m pip install --no-deps -r requirements-speech.lock -r requirements-transcription.lock "chatterbox-tts==0.1.7"
    if ($LASTEXITCODE) { throw "Installing the pinned speech runtime failed." }
    & $speechPython -c "import torch, soundfile; from faster_whisper import WhisperModel; from chatterbox.tts_turbo import ChatterboxTurboTTS; print('Speech imports OK. CUDA available:', torch.cuda.is_available())"
    if ($LASTEXITCODE) { throw "Speech runtime import check failed." }
    if ($DownloadModels) {
        & $speechPython -c "from huggingface_hub import snapshot_download; print(snapshot_download(repo_id='ResembleAI/chatterbox-turbo', allow_patterns=['*.safetensors','*.json','*.txt','*.pt','*.model']))"
        if ($LASTEXITCODE) { throw "Caching Chatterbox model weights failed." }
        & $speechPython -c "from faster_whisper.utils import download_model; print(download_model('distil-large-v3'))"
        if ($LASTEXITCODE) { throw "Caching Whisper model weights failed." }
        & $speechPython tools/download_portuguese_models.py
        if ($LASTEXITCODE) { throw "Caching multilingual speech models failed. Retry setup-portuguese.ps1." }
    }
    Write-Host "Speech runtime ready. It loads lazily when a voice is prepared or tested."
    Write-Host "Cached Hugging Face weights are shared by Windows user account. Use -DownloadModels only if missing."
} finally { Pop-Location }
