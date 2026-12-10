<#
.SYNOPSIS
    Start SwCadAi.DotNetBridge.exe (when built), swd_http_supervisor.py, and control_plane_agent.py in the background.
#>
param(
    [int]$SwdPort = 8765,
    [int]$AdminPort = 8766,
    [int]$DotNetPort = 8788
)

$ErrorActionPreference = "Stop"

$KitDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $KitDir
$LogsDir = Join-Path $KitDir "logs"
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$PidFile = Join-Path $LogsDir "worker.pids.json"
$DotNetCsproj = Join-Path $RepoRoot "dotnet\SwCadAi.DotNetBridge\SwCadAi.DotNetBridge.csproj"
$DotNetExe = Join-Path $RepoRoot "dotnet\SwCadAi.DotNetBridge\bin\Release\net8.0-windows\SwCadAi.DotNetBridge.exe"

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
$DotNetOut = Join-Path $LogsDir "dotnet_bridge.out.log"
$DotNetErr = Join-Path $LogsDir "dotnet_bridge.err.log"

$DotNetPid = $null
if (-not (Test-Path $DotNetExe) -and (Test-Path $DotNetCsproj)) {
    $DotNetCmd = Get-Command dotnet -ErrorAction SilentlyContinue
    if ($DotNetCmd) {
        Write-Host "Building SwCadAi.DotNetBridge (Release) ..." -ForegroundColor Cyan
        & dotnet build $DotNetCsproj -c Release --nologo | Out-Null
    }
}

if (Test-Path $DotNetExe) {
    $ExistingDotNet = Get-Process -Name "SwCadAi.DotNetBridge" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($ExistingDotNet) {
        $DotNetPid = $ExistingDotNet.Id
        Write-Host "Reusing running SwCadAi.DotNetBridge (PID $DotNetPid) on 127.0.0.1:$DotNetPort" -ForegroundColor Yellow
    } else {
        $DotNetProc = Start-Process -FilePath $DotNetExe `
            -ArgumentList @("http://127.0.0.1:$DotNetPort/") `
            -WorkingDirectory $RepoRoot `
            -WindowStyle Hidden `
            -RedirectStandardOutput $DotNetOut `
            -RedirectStandardError $DotNetErr `
            -PassThru
        $DotNetPid = $DotNetProc.Id
    }
} else {
    Write-Warning "SwCadAi.DotNetBridge.exe not found at $DotNetExe; running without .NET sidecar."
}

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
    dotnet_bridge_pid = $DotNetPid
    swd_supervisor_pid = $SwdProc.Id
    control_plane_pid = $AdminProc.Id
    started_utc = (Get-Date).ToUniversalTime().ToString("o")
} | ConvertTo-Json

Set-Content -Path $PidFile -Value $PidData -Encoding UTF8
Write-Host "Started swd_http_supervisor (PID $($SwdProc.Id)) on :$SwdPort, control_plane_agent (PID $($AdminProc.Id)) on :$AdminPort, dotnet_bridge (PID $DotNetPid) on 127.0.0.1:$DotNetPort" -ForegroundColor Green
