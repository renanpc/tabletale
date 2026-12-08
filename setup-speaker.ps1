param([switch]$CompareModels,[switch]$Segmentation)
$ErrorActionPreference = 'Stop'
function Get-ArtifactHash([string]$Path) {
    $stream = [System.IO.File]::OpenRead($Path)
    $hasher = [System.Security.Cryptography.SHA256]::Create()
    try { return ([System.BitConverter]::ToString($hasher.ComputeHash($stream))).Replace('-', '').ToLowerInvariant() }
    finally { $hasher.Dispose(); $stream.Dispose() }
}
Push-Location $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath '.speaker-venv\Scripts\python.exe')) {
        & .\.venv\Scripts\python.exe -m venv .speaker-venv
        if ($LASTEXITCODE) { throw 'Creating the dedicated CPU speaker environment failed.' }
    }
    & .\.speaker-venv\Scripts\python.exe -m pip install --no-deps -r requirements-speaker.lock
    if ($LASTEXITCODE) { throw 'Installing the pinned CPU speaker runtime failed.' }
    $catalogJson = & .\.venv\Scripts\python.exe tools\speaker_setup_info.py catalog
    if ($LASTEXITCODE) { throw 'Reading the speaker artifact catalog failed.' }
    $catalog = $catalogJson | ConvertFrom-Json
    New-Item -ItemType Directory -Force -Path 'models\speaker' | Out-Null
    $items = @(@{artifact=$catalog.models.resnet34;release=$catalog.model_release},@{artifact=$catalog.vad;release=$catalog.vad_release})
    if ($CompareModels) { $items += @{artifact=$catalog.models.campp;release=$catalog.model_release} }
    foreach ($item in $items) {
        $destination = Join-Path (Join-Path $PSScriptRoot 'models\speaker') $item.artifact.filename
        if ((Test-Path -LiteralPath $destination) -and (Get-ArtifactHash $destination) -eq $item.artifact.sha256) { continue }
        $temporary = $destination + '.download'
        Invoke-WebRequest -Uri ($item.release + [Uri]::EscapeDataString($item.artifact.filename)) -OutFile $temporary
        if ((Get-ArtifactHash $temporary) -ne $item.artifact.sha256) { throw 'Speaker model hash mismatch. The untrusted download was not installed.' }
        Move-Item -LiteralPath $temporary -Destination $destination -Force
    }
    if ($Segmentation) {
        $segmentationCatalog = $catalog.segmentation
        $archivePath = Join-Path (Join-Path $PSScriptRoot 'models\speaker') $segmentationCatalog.filename
        if (-not (Test-Path -LiteralPath $archivePath) -or (Get-ArtifactHash $archivePath) -ne $segmentationCatalog.sha256) {
            Invoke-WebRequest -Uri ($segmentationCatalog.release + $segmentationCatalog.filename) -OutFile ($archivePath + '.download')
            if ((Get-ArtifactHash ($archivePath + '.download')) -ne $segmentationCatalog.sha256) { throw 'Segmentation archive hash mismatch; it was not installed.' }
            Move-Item -LiteralPath ($archivePath + '.download') -Destination $archivePath -Force
        }
        & .\.venv\Scripts\python.exe tools\install_segmentation_models.py $archivePath
        if ($LASTEXITCODE) { throw 'Installing the verified segmentation files failed.' }
    }
    & .\.speaker-venv\Scripts\python.exe tools\speaker_setup_info.py runtime $catalog.runtime_version
    if ($LASTEXITCODE) { throw 'CPU speaker import failed.' }
    Write-Host 'Speaker setup finished. Enroll and confirm several recordings per player, then calibrate through the actual room microphone.'
} finally { Pop-Location }
