$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $speechInterpreter = & .\.venv\Scripts\python.exe -c 'from rpg_platform.config import Settings; print(Settings.load().speech_python)'
    if ($LASTEXITCODE -or -not (Test-Path -LiteralPath $speechInterpreter)) { throw 'Configure the speech runtime using setup-speech.ps1 first.' }
    & $speechInterpreter tools/download_portuguese_models.py
    if ($LASTEXITCODE) { throw 'Caching Portuguese model weights failed. Retry setup-portuguese.ps1.' }
    Write-Host 'Portuguese models cached. Select Português (Brasil) in Character profile > Conversation language.'
} finally { Pop-Location }
