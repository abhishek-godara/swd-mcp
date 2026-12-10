<#
.SYNOPSIS
    Stop SwCadAi.DotNetBridge.exe, swd_http_supervisor.py, control_plane_agent.py, and any active screen curtain.
#>
$ErrorActionPreference = "SilentlyContinue"

$KitDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$LogsDir = Join-Path $KitDir "logs"
$PidFile = Join-Path $LogsDir "worker.pids.json"
$CurtainLock = Join-Path $LogsDir "curtain.lock"

if (Test-Path $CurtainLock) {
    Remove-Item -Path $CurtainLock -Force
}

if (Test-Path $PidFile) {
    $PidData = Get-Content -Path $PidFile -Raw | ConvertFrom-Json
    foreach ($PIdVal in @($PidData.dotnet_bridge_pid, $PidData.swd_supervisor_pid, $PidData.control_plane_pid)) {
        if ($PIdVal) {
            Stop-Process -Id $PIdVal -Force -ErrorAction SilentlyContinue
        }
    }
    Remove-Item -Path $PidFile -Force
}

# Clean up any remaining SwCadAi.DotNetBridge sidecar processes
Get-Process -Name "SwCadAi.DotNetBridge" -ErrorAction SilentlyContinue | ForEach-Object {
    Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue
}

# Clean up any remaining worker python processes matching kit scripts
Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'pythonw.exe'" | ForEach-Object {
    if ($_.CommandLine -match "swd_http_supervisor\.py|control_plane_agent\.py|lab_screen_curtain\.py") {
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    }
}

Write-Host "Stopped lab worker processes." -ForegroundColor Yellow
