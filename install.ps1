<#
.SYNOPSIS
    Single-command Windows installer for swd-mcp (SolidWorks MCP Server).

.DESCRIPTION
    Installs swd-mcp into a local Python virtual environment, checks for the
    .NET 8 sidecar binary (building Release if the .NET 8 SDK is installed),
    runs the read-only `swd-doctor` check, and configures local MCP clients via
    `swd-mcp setup` with timestamped .bak backups.

    Safety guarantees:
      - Never launches, attaches to, or kills SolidWorks (SLDWORKS.exe).
      - Never modifies system PATH permanently without explicit interactive consent.
      - Respects -DryRun without creating directories or modifying files.

.PARAMETER InstallDir
    Target directory when cloning swd-mcp remotely (defaults to %LOCALAPPDATA%\swd-mcp).

.PARAMETER Clients
    Optional list of MCP clients to configure (e.g. -Clients claude-desktop,cursor).
    Defaults to all detected/supported local clients.

.PARAMETER SkipDotNetBuild
    Skip building SwdMcp.DotNetBridge even when the .NET 8 SDK is present.

.PARAMETER DryRun
    Show all planned actions without cloning, installing, building, or editing configs.

.PARAMETER InstallSkill
    Also install the companion skills/swd-engineering/ skill bundle.

.PARAMETER NoSetup
    Skip running `swd-mcp setup`.
#>

[CmdletBinding()]
param(
    [string]$InstallDir = "$env:LOCALAPPDATA\swd-mcp",
    [string[]]$Clients = @(),
    [switch]$SkipDotNetBuild,
    [switch]$DryRun,
    [switch]$InstallSkill,
    [switch]$NoSetup
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoUrl = "https://github.com/abhishek-godara/swd-mcp.git"

function Write-Step {
    param([string]$Message)
    Write-Host "[swd-mcp] $Message" -ForegroundColor Cyan
}

function Write-Note {
    param([string]$Message)
    Write-Host "  -> $Message" -ForegroundColor Gray
}

function Write-WarnLine {
    param([string]$Message)
    Write-Host "  [WARN] $Message" -ForegroundColor Yellow
}

function Find-PythonCandidate {
    $uvCmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($uvCmd) {
        $uvVer = (& uv --version 2>$null | Select-Object -First 1)
        if ($LASTEXITCODE -eq 0) {
            return @{ Kind = "uv"; Command = $uvCmd.Source; Label = "uv ($uvVer)" }
        }
    }

    $candidates = @(
        @{ Exe = "py"; Args = @("-3") },
        @{ Exe = "python"; Args = @() },
        @{ Exe = "python3"; Args = @() }
    )
    foreach ($cand in $candidates) {
        $cmd = Get-Command $cand.Exe -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        $checkArgs = $cand.Args + @("-c", "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}.{sys.version_info[2]}')")
        try {
            $verText = (& $cmd.Source @checkArgs 2>$null | Select-Object -First 1)
            if ($LASTEXITCODE -eq 0 -and $verText -match "^(\d+)\.(\d+)\.(\d+)$") {
                $major = [int]$Matches[1]
                $minor = [int]$Matches[2]
                if ($major -gt 3 -or ($major -eq 3 -and $minor -ge 10)) {
                    return @{
                        Kind    = "python"
                        Command = $cmd.Source
                        Args    = $cand.Args
                        Version = $verText
                        Major   = $major
                        Minor   = $minor
                        Label   = "$($cand.Exe) ($verText)"
                    }
                }
            }
        }
        catch {
            continue
        }
    }
    return $null
}

# 1. Determine repository location (local checkout vs remote clone)
$ScriptRoot = if ($PSScriptRoot) { $PSScriptRoot } else { "" }
$IsLocalRepo = (
    $ScriptRoot -and
    (Test-Path (Join-Path $ScriptRoot "pyproject.toml")) -and
    (Test-Path (Join-Path $ScriptRoot "src\swd_mcp"))
)

if ($IsLocalRepo -and -not $PSBoundParameters.ContainsKey("InstallDir")) {
    $TargetRepo = (Resolve-Path $ScriptRoot).Path
    Write-Step "Using local swd-mcp checkout: $TargetRepo"
}
else {
    $TargetRepo = $InstallDir
    if (Test-Path (Join-Path $TargetRepo ".git")) {
        Write-Step "Existing checkout found at $TargetRepo"
        if ($DryRun) {
            Write-Note "DRY RUN: git -C `"$TargetRepo`" pull --ff-only"
        }
        elseif (Get-Command git -ErrorAction SilentlyContinue) {
            & git -C $TargetRepo pull --ff-only
            if ($LASTEXITCODE -ne 0) {
                Write-WarnLine "git pull --ff-only exited with code $LASTEXITCODE; continuing with existing files."
            }
        }
        else {
            Write-WarnLine "git not found; continuing with existing checkout at $TargetRepo."
        }
    }
    elseif (Test-Path (Join-Path $TargetRepo "pyproject.toml")) {
        Write-Step "Using existing repo directory: $TargetRepo"
    }
    else {
        Write-Step "Cloning swd-mcp into $TargetRepo"
        if ($DryRun) {
            Write-Note "DRY RUN: git clone $RepoUrl `"$TargetRepo`""
        }
        else {
            if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
                throw "git is required to clone $RepoUrl. Install Git for Windows (https://git-scm.com/) or run install.ps1 from an extracted checkout."
            }
            $parentDir = Split-Path -Parent $TargetRepo
            if ($parentDir -and -not (Test-Path $parentDir)) {
                New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
            }
            & git clone $RepoUrl $TargetRepo
            if ($LASTEXITCODE -ne 0) {
                throw "git clone failed with exit code $LASTEXITCODE."
            }
        }
    }
}

# 2. Check Python 3.10+ / uv
Write-Step "Checking Python / uv environment..."
$PyTool = Find-PythonCandidate
if (-not $PyTool) {
    throw "Python 3.11+ (or uv) was not found. Install Python 3.11+ from https://www.python.org/downloads/ or uv from https://docs.astral.sh/uv/."
}
Write-Note "Found: $($PyTool.Label)"
if ($PyTool.Kind -eq "python" -and $PyTool.Major -eq 3 -and $PyTool.Minor -eq 10) {
    Write-WarnLine "Python 3.10 detected, but pyproject.toml requires Python >= 3.11. Install Python 3.11+ or uv if installation fails."
}

$VenvDir = Join-Path $TargetRepo ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$VenvDoctor = Join-Path $VenvDir "Scripts\swd-doctor.exe"
$VenvCli = Join-Path $VenvDir "Scripts\swd-mcp.exe"

# 3. Create .venv
Write-Step "Preparing virtual environment at $VenvDir"
if (Test-Path $VenvPython) {
    Write-Note "Reusing existing .venv"
}
elseif ($DryRun) {
    if ($PyTool.Kind -eq "uv") {
        Write-Note "DRY RUN: uv venv `"$VenvDir`" --python 3.12"
    }
    else {
        Write-Note "DRY RUN: $($PyTool.Label) -m venv `"$VenvDir`""
    }
}
else {
    if ($PyTool.Kind -eq "uv") {
        & $PyTool.Command venv $VenvDir
        if ($LASTEXITCODE -ne 0) {
            throw "uv venv failed with exit code $LASTEXITCODE."
        }
    }
    else {
        $venvArgs = $PyTool.Args + @("-m", "venv", $VenvDir)
        & $PyTool.Command @venvArgs
        if ($LASTEXITCODE -ne 0) {
            throw "python -m venv failed with exit code $LASTEXITCODE."
        }
    }
}

# 4. Editable install of swd-mcp with CAD and remote relay extras
Write-Step "Installing swd-mcp[cad,remote] (editable)..."
$InstallSpec = "${TargetRepo}[cad,remote]"
if ($DryRun) {
    if ($PyTool.Kind -eq "uv") {
        Write-Note "DRY RUN: uv pip install --python `"$VenvPython`" -e `"$InstallSpec`""
    }
    else {
        Write-Note "DRY RUN: `"$VenvPython`" -m pip install -e `"$InstallSpec`""
    }
}
else {
    if ($PyTool.Kind -eq "uv") {
        & $PyTool.Command pip install --python $VenvPython -e $InstallSpec
        if ($LASTEXITCODE -ne 0) {
            throw "uv pip install failed with exit code $LASTEXITCODE."
        }
    }
    else {
        & $VenvPython -m pip install --upgrade pip
        & $VenvPython -m pip install -e $InstallSpec
        if ($LASTEXITCODE -ne 0) {
            throw "pip install -e failed with exit code $LASTEXITCODE."
        }
    }
}

# 5. Check for .NET 8 sidecar binary (build Release only if absent and SDK installed)
Write-Step "Checking .NET 8 SolidWorks COM sidecar..."
$PrebuiltSidecar = Join-Path $TargetRepo "sidecar\SwdMcp.DotNetBridge.exe"
$ReleaseSidecar = Join-Path $TargetRepo "dotnet\SwdMcp.DotNetBridge\bin\Release\net8.0-windows\SwdMcp.DotNetBridge.exe"
$CsprojPath = Join-Path $TargetRepo "dotnet\SwdMcp.DotNetBridge\SwdMcp.DotNetBridge.csproj"

if (Test-Path $PrebuiltSidecar) {
    Write-Note "Found prebuilt self-contained sidecar: $PrebuiltSidecar"
}
elseif (Test-Path $ReleaseSidecar) {
    Write-Note "Found compiled Release sidecar: $ReleaseSidecar"
}
elseif ($SkipDotNetBuild) {
    Write-Note "Skipped .NET sidecar build (-SkipDotNetBuild)."
}
elseif (-not (Test-Path $CsprojPath)) {
    Write-WarnLine "Sidecar project not found at $CsprojPath."
}
else {
    $dotnetCmd = Get-Command dotnet -ErrorAction SilentlyContinue
    $hasNet8Sdk = $false
    if ($dotnetCmd) {
        $sdks = (& $dotnetCmd.Source --list-sdks 2>$null)
        if ($LASTEXITCODE -eq 0 -and ($sdks | Where-Object { $_ -match "^8\." })) {
            $hasNet8Sdk = $true
        }
    }

    if ($hasNet8Sdk) {
        if ($DryRun) {
            Write-Note "DRY RUN: dotnet build -c Release `"$CsprojPath`""
        }
        else {
            Write-Note "Building Release SwdMcp.DotNetBridge..."
            & $dotnetCmd.Source build -c Release $CsprojPath
            if ($LASTEXITCODE -ne 0) {
                Write-WarnLine "dotnet build exited with code $LASTEXITCODE. Python tools still work; check SolidWorks interop DLL paths."
            }
        }
    }
    else {
        Write-WarnLine ".NET 8 SDK was not found."
        Write-Note "To enable the fast early-bound .NET 8 sidecar (11 SolidWorks interop DLLs), either:"
        Write-Note "  1) Download the prebuilt sidecar zip from GitHub Releases and extract to: $TargetRepo\sidecar\"
        Write-Note "  2) Install the .NET 8 SDK (https://dotnet.microsoft.com/download/dotnet/8.0) and run:"
        Write-Note "     dotnet build -c Release `"$CsprojPath`""
    }
}
Write-Note "Security note: locally built or release-bundled SwdMcp.DotNetBridge.exe is unsigned unless separately Authenticode-signed."

# 5b. Detect local SolidWorks installation (read-only registry/path check; never launches SolidWorks)
$SwExeCandidates = @(
    "C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\SLDWORKS.exe",
    "D:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\SLDWORKS.exe"
)
$FoundSwExe = $SwExeCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($FoundSwExe) {
    Write-Note "Detected SolidWorks executable: $FoundSwExe"
}
else {
    Write-WarnLine "Default SLDWORKS.exe path not found; offline/STEP tools still work, verify SW install path if needed."
}

# 6. Run read-only swd-doctor
Write-Step "Running read-only diagnostics (swd-doctor)..."
if ($DryRun) {
    Write-Note "DRY RUN: swd-doctor (skipped in dry-run)"
}
elseif (Test-Path $VenvDoctor) {
    & $VenvDoctor
}
elseif (Test-Path $VenvPython) {
    & $VenvPython -m swd_mcp.cli doctor
}
else {
    Write-WarnLine "swd-doctor not yet installed; skipping diagnostics."
}

# 7. Configure local MCP clients (automatic .bak backups)
if ($NoSetup) {
    Write-Step "Skipping client setup (-NoSetup)."
}
else {
    Write-Step "Configuring local MCP clients (with timestamped .bak backups)..."
    $ClientArg = if ($Clients -and $Clients.Count -gt 0) { ($Clients -join ",") } else { "all" }
    $SetupArgs = @("setup", "--client", $ClientArg, "--python-exe", $VenvPython, "--repo-dir", $TargetRepo)
    if ((Test-Path $PrebuiltSidecar) -or (Test-Path $ReleaseSidecar)) {
        $SetupArgs += "--auto-start-dotnet"
    }
    if ($InstallSkill) { $SetupArgs += "--install-skill" }
    if ($DryRun) { $SetupArgs += "--dry-run" }

    if ($DryRun -and -not (Test-Path $VenvPython)) {
        Write-Note "DRY RUN: swd-mcp $($SetupArgs -join ' ')"
    }
    elseif (Test-Path $VenvCli) {
        & $VenvCli @SetupArgs
    }
    else {
        & $VenvPython -m swd_mcp.cli @SetupArgs
    }
}

# 8. Optional informational PATH notice (never modifies PATH permanently without prompt)
$ScriptsDir = Join-Path $VenvDir "Scripts"
Write-Step "Done."
Write-Note "CLI binaries live in: $ScriptsDir"
if (-not $DryRun -and [Environment]::UserInteractive -and -not ($env:PATH -split ";" | Where-Object { $_ -ieq $ScriptsDir })) {
    Write-Note "System/User PATH was NOT modified automatically."
    try {
        $reply = Read-Host "Add '$ScriptsDir' to your User PATH now? [y/N]"
        if ($reply -match "^(?i)y(es)?$") {
            $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
            $newPath = if ($userPath) { "$userPath;$ScriptsDir" } else { $ScriptsDir }
            [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
            Write-Note "Added to User PATH. Open a new terminal to use 'swd-mcp' and 'swd-doctor' directly."
        }
    }
    catch {
        Write-Note "Non-interactive shell detected; leaving User PATH unchanged."
    }
}
Write-Note "Next step: restart your MCP client (Claude Desktop, Cursor, VS Code, Gemini CLI, Antigravity, or Codex)."
