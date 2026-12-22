<#
.SYNOPSIS
    Build BOTH downloadable GitHub Release editions into dist\:
      1. Local Desktop Edition:      dist\swd-mcp-<Version>-desktop-win-x64.mcpb
      2. Remote Web-Chatbot Edition: dist\swd-mcp-<Version>-remote-web-win-x64.zip
    Leaves scripts\publish_sidecar.ps1 and local stdio untouched.
#>

[CmdletBinding()]
param(
    [string]$Version = "v3.3",
    [string]$Configuration = "Release",
    [string]$Runtime = "win-x64",
    [string]$OutputRoot = "dist"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$DistDir = if ([System.IO.Path]::IsPathRooted($OutputRoot)) { $OutputRoot } else { Join-Path $RepoRoot $OutputRoot }

# 1. Build Local Desktop Edition (.mcpb + self-contained sidecar)
& (Join-Path $PSScriptRoot "publish_sidecar.ps1") -Configuration $Configuration -Runtime $Runtime -Version $Version -OutputRoot $DistDir
$OrigMcpb = Join-Path $DistDir "swd-mcp-$Version-$Runtime.mcpb"
$DesktopMcpb = Join-Path $DistDir "swd-mcp-$Version-desktop-$Runtime.mcpb"
if (Test-Path $OrigMcpb) {
    Move-Item -Force $OrigMcpb $DesktopMcpb
}

# 2. Build Remote Web-Chatbot Edition (.zip)
$RemoteStage = Join-Path $DistDir "_remote_stage"
$RemoteZip = Join-Path $DistDir "swd-mcp-$Version-remote-web-$Runtime.zip"
if (Test-Path $RemoteStage) { Remove-Item -Recurse -Force $RemoteStage }
if (Test-Path $RemoteZip) { Remove-Item -Force $RemoteZip }

try {
    New-Item -ItemType Directory -Path $RemoteStage -Force | Out-Null
    Copy-Item -Recurse -Force (Join-Path $RepoRoot "src") (Join-Path $RemoteStage "src")
    Get-ChildItem -Path (Join-Path $RemoteStage "src") -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
    Copy-Item -Recurse -Force (Join-Path $DistDir "sidecar") (Join-Path $RemoteStage "sidecar")
    New-Item -ItemType Directory -Path (Join-Path $RemoteStage "scripts") -Force | Out-Null
    Copy-Item -Force (Join-Path $PSScriptRoot "setup_remote_task.ps1") (Join-Path $RemoteStage "scripts\setup_remote_task.ps1")
    New-Item -ItemType Directory -Path (Join-Path $RemoteStage "docs") -Force | Out-Null
    Copy-Item -Force (Join-Path $RepoRoot "docs\REMOTE_WEB_CHATBOT_SETUP.md") (Join-Path $RemoteStage "docs\REMOTE_WEB_CHATBOT_SETUP.md")
    foreach ($meta in @("pyproject.toml", "LICENSE", "SECURITY.md", "README.md")) {
        $p = Join-Path $RepoRoot $meta
        if (Test-Path $p) { Copy-Item -Force $p (Join-Path $RemoteStage $meta) }
    }

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::CreateFromDirectory($RemoteStage, $RemoteZip)
}
finally {
    if (Test-Path $RemoteStage) { Remove-Item -Recurse -Force $RemoteStage }
}

Write-Host ""
Write-Host "Built both release editions:" -ForegroundColor Green
Get-Item $DesktopMcpb, $RemoteZip | Select-Object Name, Length | Format-Table -AutoSize
Write-Host "Upload BOTH files to GitHub Release $Version so users pick the edition they need." -ForegroundColor Cyan
