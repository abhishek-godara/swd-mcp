<#
.SYNOPSIS
    Register an always-on interactive Windows Scheduled Task for swd-mcp Remote-Safe HTTP mode.

.DESCRIPTION
    Leaves your local stdio setup completely untouched. Starts:
      1. SwdMcp.DotNetBridge.exe on 127.0.0.1:8788
      2. swd-mcp serve --transport http --remote-safe --allowed-dir <AllowedDir> on 127.0.0.1:<Port>
    inside your logged-in Windows user session (required by SolidWorks COM).
    Stores your bearer token inside your user environment or a user-only file; never commits it.
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$AllowedDir,
    [int]$Port = 8765,
    [string]$AllowedHost = "",
    [string]$TaskName = "swd-mcp-remote-safe",
    [switch]$Unregister,
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if ($Unregister) {
    if ($DryRun) {
        Write-Host "[DRY RUN] Would unregister Scheduled Task '$TaskName'"
    }
    else {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
        Write-Host "Unregistered Scheduled Task '$TaskName'."
    }
    exit 0
}

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$ResolvedDir = [System.IO.Path]::GetFullPath($AllowedDir)
if (-not (Test-Path $ResolvedDir) -and -not $DryRun) {
    New-Item -ItemType Directory -Path $ResolvedDir -Force | Out-Null
}

$PyExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PyExe)) {
    $PyExe = (Get-Command python).Source
}

$TokenDir = Join-Path $env:USERPROFILE ".swd_mcp"
$TokenFile = Join-Path $TokenDir "remote_token.txt"
if (-not $DryRun) {
    New-Item -ItemType Directory -Path $TokenDir -Force | Out-Null
    if (-not (Test-Path $TokenFile)) {
        $bytes = New-Object byte[] 32
        [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
        $token = [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")
        [System.IO.File]::WriteAllText($TokenFile, $token, (New-Object System.Text.UTF8Encoding($false)))
        Write-Host "Generated new bearer token saved to: $TokenFile" -ForegroundColor Green
    }
}

$HostArg = if ($AllowedHost) { " --allowed-host `"$AllowedHost`"" } else { "" }
$LauncherPath = Join-Path $TokenDir "start_remote_safe.ps1"
$LauncherBody = @"
`$env:SWD_REMOTE_TOKEN = (Get-Content -Raw "$TokenFile").Trim()
`$env:SW_CAD_AI_AUTO_START_DOTNET = "1"
& "$PyExe" -m swd_mcp.cli serve --transport http --remote-safe --host 127.0.0.1 --port $Port --allowed-dir "$ResolvedDir"$HostArg
"@

if ($DryRun) {
    Write-Host "[DRY RUN] Would create launcher: $LauncherPath"
    Write-Host $LauncherBody
    Write-Host "[DRY RUN] Would register Scheduled Task '$TaskName' at logon for $env:USERNAME (Interactive)"
    exit 0
}

[System.IO.File]::WriteAllText($LauncherPath, $LauncherBody, (New-Object System.Text.UTF8Encoding($false)))

$Action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Minimized -ExecutionPolicy Bypass -File `"$LauncherPath`""
$Trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$Principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Principal $Principal -Settings $Settings -Force | Out-Null
Write-Host "Registered Scheduled Task '$TaskName' (Interactive logon, auto-restart on failure)." -ForegroundColor Cyan
Write-Host ""
Write-Host "Next step — pick ONE encrypted tunnel (NO open router ports):" -ForegroundColor Yellow
Write-Host "  - Private (your own devices): tailscale serve https / http://127.0.0.1:$Port"
Write-Host "  - Public HTTPS (ChatGPT/Claude.ai): cloudflared tunnel --url http://127.0.0.1:$Port"
Write-Host "    (pass your tunnel hostname via -AllowedHost <your-domain>)"
Write-Host "  - Token file: $TokenFile"
