<#
.SYNOPSIS
    Harden a college lab Windows PC for unattended Remote SolidWorks Worker operation.
    MUST be run as Administrator on the lab PC (DO NOT run on personal laptop).
#>
param(
    [int]$SwdPort = 8765,
    [int]$AdminPort = 8766,
    [string]$TaskName = "SW_Lab_Worker_AutoBoot"
)

$ErrorActionPreference = "Stop"

$IsAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $IsAdmin) {
    Write-Error "harden_lab_pc.ps1 must be run as Administrator."
    exit 1
}

$KitDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$StartScript = Join-Path $KitDir "start_lab_worker.ps1"

Write-Host "=== Hardening Lab PC ===" -ForegroundColor Cyan

# 1. Power settings: Power button = Do nothing (0), Sleep/Hibernate = Never (0)
powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS PBUTTONACTION 0
powercfg /setdcvalueindex SCHEME_CURRENT SUB_BUTTONS PBUTTONACTION 0
powercfg /change standby-timeout-ac 0
powercfg /change standby-timeout-dc 0
powercfg /change hibernate-timeout-ac 0
powercfg /change hibernate-timeout-dc 0
powercfg /setactive SCHEME_CURRENT
Write-Host "Configured powercfg (power button=Do nothing, sleep/hibernate=0)" -ForegroundColor Green

# 2. Prevent accidental shutdown from login screen or Start menu
Set-ItemProperty -Path "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System" -Name "ShutdownWithoutLogon" -Value 0 -Type DWord
$ExplorerPol = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Policies\Explorer"
if (-not (Test-Path $ExplorerPol)) { New-Item -Path $ExplorerPol -Force | Out-Null }
Set-ItemProperty -Path $ExplorerPol -Name "NoClose" -Value 1 -Type DWord
Write-Host "Set ShutdownWithoutLogon=0 and NoClose=1" -ForegroundColor Green

# 3. Task Scheduler auto-boot at Startup & Logon with RestartCount 999
$Action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$StartScript`""
$TriggerStartup = New-ScheduledTaskTrigger -AtStartup
$TriggerLogon = New-ScheduledTaskTrigger -AtLogOn
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit (New-TimeSpan -Days 365)
$Principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger @($TriggerStartup, $TriggerLogon) -Settings $Settings -Principal $Principal -Force | Out-Null
Write-Host "Registered Scheduled Task: $TaskName (RestartCount=999)" -ForegroundColor Green

# 4. Tailscale-only Windows Firewall rules for ports 8765 and 8766
foreach ($Port in @($SwdPort, $AdminPort)) {
    $AllowRule = "SW_Lab_Allow_Tailscale_$Port"
    $BlockRule = "SW_Lab_Block_Public_$Port"
    Remove-NetFirewallRule -DisplayName $AllowRule -ErrorAction SilentlyContinue
    Remove-NetFirewallRule -DisplayName $BlockRule -ErrorAction SilentlyContinue

    New-NetFirewallRule -DisplayName $AllowRule -Direction Inbound -Protocol TCP -LocalPort $Port -RemoteAddress @("100.64.0.0/10", "127.0.0.1") -Action Allow -Profile Any | Out-Null
    New-NetFirewallRule -DisplayName $BlockRule -Direction Inbound -Protocol TCP -LocalPort $Port -Action Block -Profile Public,Private,Domain | Out-Null
}
Write-Host "Configured Tailscale-only firewall rules for ports $SwdPort and $AdminPort" -ForegroundColor Green
