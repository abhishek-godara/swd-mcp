<#
.SYNOPSIS
    Start swd_http_supervisor.py and control_plane_agent.py in the background.
#>
param(
    [int]$SwdPort = 8765,
    [int]$AdminPort = 8766
)

$ErrorActionPreference = "Stop"

$KitDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $KitDir
$LogsDir = Join-Path $KitDir "logs"
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$PidFile = Join-Path $LogsDir "worker.pids.json"

if (-not (Test-Path $LogsDir)) {
    New-Item -ItemType Directory -Path $LogsDir -Force | Out-Null
}
if (-not (Test-Path $VenvPython)) {
    Write-Error "Virtual environment not found at $VenvPython. Run setup_lab_pc.ps1 first."
    exit 1
}

$SwdOut = Join-Path $LogsDir "swd_supervisor.out.log"
$SwdErr = Join-Path $LogsDir "swd_supervisor.err.log"
$AdminOut = Join-Path $LogsDir "control_plane.out.log"
$AdminErr = Join-Path $LogsDir "control_plane.err.log"

$SwdProc = Start-Process -FilePath $VenvPython `
    -ArgumentList @((Join-Path $KitDir "swd_http_supervisor.py"), "--port", "$SwdPort") `
    -WorkingDirectory $RepoRoot `
    -WindowStyle Hidden `
    -RedirectStandardOutput $SwdOut `
    -RedirectStandardError $SwdErr `
    -PassThru

$AdminProc = Start-Process -FilePath $VenvPython `
    -ArgumentList @((Join-Path $KitDir "control_plane_agent.py"), "--port", "$AdminPort") `
    -WorkingDirectory $RepoRoot `
    -WindowStyle Hidden `
    -RedirectStandardOutput $AdminOut `
    -RedirectStandardError $AdminErr `
    -PassThru

$PidData = @{
    swd_supervisor_pid = $SwdProc.Id
    control_plane_pid = $AdminProc.Id
    started_utc = (Get-Date).ToUniversalTime().ToString("o")
} | ConvertTo-Json

Set-Content -Path $PidFile -Value $PidData -Encoding UTF8
Write-Host "Started swd_http_supervisor (PID $($SwdProc.Id)) on :$SwdPort and control_plane_agent (PID $($AdminProc.Id)) on :$AdminPort" -ForegroundColor Green
