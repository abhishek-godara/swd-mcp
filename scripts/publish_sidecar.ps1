<#
.SYNOPSIS
    Publish the self-contained win-x64 .NET 8 sidecar and package the .mcpb bundle.

.DESCRIPTION
    Publishes SwCadAi.DotNetBridge as a self-contained single-directory win-x64
    deployment into dist\sidecar, then packages dist\swd-mcp-v3.2-win-x64.mcpb
    (ZIP archive) combining mcpb\manifest.json (when present), server source
    files, skill files (when present), and the published sidecar.

    Note: The published SwCadAi.DotNetBridge.exe is unsigned unless separately
    Authenticode-signed in a release pipeline.
#>

[CmdletBinding()]
param(
    [string]$Configuration = "Release",
    [string]$Runtime = "win-x64",
    [string]$Version = "v3.2",
    [string]$OutputRoot = "dist"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$CsprojPath = Join-Path $RepoRoot "dotnet\SwCadAi.DotNetBridge\SwCadAi.DotNetBridge.csproj"

if (-not (Test-Path $CsprojPath)) {
    throw "Could not find sidecar project at $CsprojPath"
}

$DotnetCmd = Get-Command dotnet -ErrorAction SilentlyContinue
if (-not $DotnetCmd) {
    throw ".NET 8 SDK ('dotnet') not found in PATH."
}

$DistDir = if ([System.IO.Path]::IsPathRooted($OutputRoot)) {
    $OutputRoot
}
else {
    Join-Path $RepoRoot $OutputRoot
}
$SidecarOut = Join-Path $DistDir "sidecar"
$BundleName = "swd-mcp-$Version-$Runtime.mcpb"
$BundlePath = Join-Path $DistDir $BundleName
$StageDir = Join-Path $DistDir "_mcpb_stage"

if (-not (Test-Path $DistDir)) {
    New-Item -ItemType Directory -Path $DistDir -Force | Out-Null
}
if (Test-Path $SidecarOut) {
    Remove-Item -Path $SidecarOut -Recurse -Force
}

Write-Host "[publish_sidecar] Publishing self-contained $Runtime ($Configuration) sidecar to $SidecarOut" -ForegroundColor Cyan
& $DotnetCmd.Source publish $CsprojPath -c $Configuration -r $Runtime --self-contained true -o $SidecarOut
if ($LASTEXITCODE -ne 0) {
    throw "dotnet publish failed with exit code $LASTEXITCODE."
}

$SidecarExe = Join-Path $SidecarOut "SwCadAi.DotNetBridge.exe"
if (-not (Test-Path $SidecarExe)) {
    throw "Expected published executable missing: $SidecarExe"
}

Write-Host "[publish_sidecar] Staging MCP bundle: $BundlePath" -ForegroundColor Cyan
if (Test-Path $StageDir) {
    Remove-Item -Path $StageDir -Recurse -Force
}
if (Test-Path $BundlePath) {
    Remove-Item -Path $BundlePath -Force
}

try {
    New-Item -ItemType Directory -Path $StageDir -Force | Out-Null

    # Copy mcpb\ contents (including manifest.json) when present
    $McpbDir = Join-Path $RepoRoot "mcpb"
    $ManifestPath = Join-Path $McpbDir "manifest.json"
    if (Test-Path $ManifestPath) {
        Copy-Item -Path (Join-Path $McpbDir "*") -Destination $StageDir -Recurse -Force
    }
    elseif (Test-Path $McpbDir) {
        Copy-Item -Path (Join-Path $McpbDir "*") -Destination $StageDir -Recurse -Force
        Write-Warning "mcpb\ directory exists, but manifest.json was not found."
    }
    else {
        Write-Warning "mcpb\manifest.json not found; packaging bundle without manifest.json."
    }

    # Copy Python server package & top-level metadata
    $SrcSource = Join-Path $RepoRoot "src"
    if (Test-Path $SrcSource) {
        Copy-Item -Path $SrcSource -Destination (Join-Path $StageDir "src") -Recurse -Force
        Get-ChildItem -Path (Join-Path $StageDir "src") -Recurse -Directory -Filter "__pycache__" |
            Remove-Item -Recurse -Force
        Get-ChildItem -Path (Join-Path $StageDir "src") -Recurse -File -Include "*.pyc","*.pyo" |
            Remove-Item -Force
    }

    foreach ($metaFile in @("pyproject.toml", "LICENSE", "README.md")) {
        $fullMeta = Join-Path $RepoRoot $metaFile
        if (Test-Path $fullMeta) {
            Copy-Item -Path $fullMeta -Destination (Join-Path $StageDir $metaFile) -Force
        }
    }

    # Copy companion skill if present
    $SkillSource = Join-Path $RepoRoot "skills\swd-engineering"
    if (Test-Path $SkillSource) {
        $SkillDest = Join-Path $StageDir "skills\swd-engineering"
        New-Item -ItemType Directory -Path (Split-Path -Parent $SkillDest) -Force | Out-Null
        Copy-Item -Path $SkillSource -Destination $SkillDest -Recurse -Force
    }

    # Copy published self-contained sidecar
    Copy-Item -Path $SidecarOut -Destination (Join-Path $StageDir "sidecar") -Recurse -Force

    # Create .mcpb ZIP directly via System.IO.Compression (PS 5.1 Compress-Archive rejects non-.zip extensions)
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::CreateFromDirectory(
        $StageDir,
        $BundlePath,
        [System.IO.Compression.CompressionLevel]::Optimal,
        $false
    )
}
finally {
    if (Test-Path $StageDir) {
        Remove-Item -Path $StageDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}

$Hash = (Get-FileHash -Path $BundlePath -Algorithm SHA256).Hash
Write-Host "[publish_sidecar] Sidecar : $SidecarExe" -ForegroundColor Green
Write-Host "[publish_sidecar] Bundle  : $BundlePath" -ForegroundColor Green
Write-Host "[publish_sidecar] SHA256  : $Hash" -ForegroundColor Green
Write-Host "[publish_sidecar] Note    : SwCadAi.DotNetBridge.exe is unsigned unless separately Authenticode-signed." -ForegroundColor Yellow
