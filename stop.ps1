$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    $pythonPath = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
    $portText = & $pythonPath -c "from rpg_platform.config import Settings; print(Settings.load().port)"
    if ($LASTEXITCODE) { throw "Cannot resolve platform configuration." }
    $managedRecord = Join-Path $PSScriptRoot "work\launcher-$([int]$portText).json"
    if ((Test-Path -LiteralPath $managedRecord) -or (Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'work') -Filter 'launcher-*.json' -ErrorAction SilentlyContinue)) {
        & $pythonPath -m rpg_platform.launcher stop
        if ($LASTEXITCODE) { throw 'Managed shutdown failed; no unrelated service was stopped.' }
        return
    }
    $listeners = Get-NetTCPConnection -LocalPort ([int]$portText) -State Listen -ErrorAction SilentlyContinue
    foreach ($listener in $listeners) {
        $ownedProcess = Get-CimInstance Win32_Process -Filter "ProcessId = $($listener.OwningProcess)"
        $launcher = Get-CimInstance Win32_Process -Filter "ProcessId = $($ownedProcess.ParentProcessId)"
        $expectedInterpreter = [System.IO.Path]::GetFullPath($pythonPath)
        $directOwner = $ownedProcess.ExecutablePath -eq $expectedInterpreter
        $launcherOwner = $launcher -and $launcher.ExecutablePath -eq $expectedInterpreter -and $launcher.CommandLine -match ' -m rpg_platform(?:\s|$)'
        if ($ownedProcess.CommandLine -notmatch ' -m rpg_platform(?:\s|$)' -or -not ($directOwner -or $launcherOwner)) {
            throw "Port belongs to another application; refusing to stop it."
        }
        & taskkill.exe /PID $ownedProcess.ProcessId /T /F | Out-Null
        if ($LASTEXITCODE) { throw "Stopping the owned platform process tree failed." }
        Write-Host "Stopped TableTale (PID $($ownedProcess.ProcessId))."
    }
    if (-not $listeners) { Write-Host "TableTale is not running on its configured port." }
} finally { Pop-Location }
