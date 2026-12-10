<#
.SYNOPSIS
    Revert harden_lab_pc.ps1 settings on a lab Windows PC.
    MUST be run as Administrator.
#>
param(
    [int]$SwdPort = 8765,
    [int]$AdminPort = 8766,
    [string]$TaskName = "SW_Lab_Worker_AutoBoot"
)

$ErrorActionPreference = "Stop"

$IsAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $IsAdmin) {
    Write-Error "unharden_lab_pc.ps1 must be run as Administrator."
    exit 1
}

Write-Host "=== Unhardening Lab PC ===" -ForegroundColor Cyan

# 1. Restore power button (Sleep=1) and default sleep timeout (30m)
powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS PBUTTONACTION 1
powercfg /setdcvalueindex SCHEME_CURRENT SUB_BUTTONS PBUTTONACTION 1
powercfg /change standby-timeout-ac 30
powercfg /change standby-timeout-dc 15
powercfg /setactive SCHEME_CURRENT

# 2. Restore shutdown UI policies
Set-ItemProperty -Path "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System" -Name "ShutdownWithoutLogon" -Value 1 -Type DWord
$ExplorerPol = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Policies\Explorer"
if (Test-Path $ExplorerPol) {
    Remove-ItemProperty -Path $ExplorerPol -Name "NoClose" -ErrorAction SilentlyContinue
}

# 3. Remove Scheduled Task
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue

# 4. Remove Tailscale firewall rules
foreach ($Port in @($SwdPort, $AdminPort)) {
    Remove-NetFirewallRule -DisplayName "SW_Lab_Allow_Tailscale_$Port" -ErrorAction SilentlyContinue
    Remove-NetFirewallRule -DisplayName "SW_Lab_Block_Public_$Port" -ErrorAction SilentlyContinue
}

Write-Host "Unharden complete." -ForegroundColor Green
