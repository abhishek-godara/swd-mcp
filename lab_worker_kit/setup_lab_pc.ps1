<#
.SYNOPSIS
    Initialize a Windows lab PC as a Remote SolidWorks Lab Worker.
#>
param(
    [string]$WorkerName = "sw-lab-1",
    [int]$SwdPort = 8765,
    [int]$AdminPort = 8766,
    [int]$DotNetPort = 8788,
    [string]$CurtainPin = ""
)

$ErrorActionPreference = "Stop"

$KitDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $KitDir
$VenvDir = Join-Path $RepoRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$EnvPath = Join-Path $KitDir ".env"
$StIgnorePath = Join-Path $RepoRoot ".stignore"
$DotNetCsproj = Join-Path $RepoRoot "dotnet\SwCadAi.DotNetBridge\SwCadAi.DotNetBridge.csproj"
$DotNetExe = Join-Path $RepoRoot "dotnet\SwCadAi.DotNetBridge\bin\Release\net8.0-windows\SwCadAi.DotNetBridge.exe"

Write-Host "=== Setting up Remote SolidWorks Lab Worker: $WorkerName ===" -ForegroundColor Cyan

if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating Python virtual environment at $VenvDir ..."
    python -m venv $VenvDir
}

Write-Host "Installing/updating dependencies in .venv ..."
& $VenvPython -m pip install --upgrade pip --quiet
& $VenvPython -m pip install -e $RepoRoot --quiet
& $VenvPython -m pip install watchfiles pywinauto python-dotenv pillow pywin32 psutil mcp uvicorn starlette httpx2 --quiet

$DefaultBackend = "python"
if (Test-Path $DotNetCsproj) {
    $DotNetCmd = Get-Command dotnet -ErrorAction SilentlyContinue
    if ($DotNetCmd) {
        Write-Host "Building SwCadAi.DotNetBridge (Release) ..." -ForegroundColor Cyan
        try {
            & dotnet build $DotNetCsproj -c Release --nologo
            if ($LASTEXITCODE -eq 0 -and (Test-Path $DotNetExe)) {
                $DefaultBackend = "dotnet"
                Write-Host "Built $DotNetExe" -ForegroundColor Green
            } else {
                Write-Warning "dotnet build failed (exit $LASTEXITCODE); falling back to Python COM backend."
            }
        } catch {
            Write-Warning "dotnet build threw an error: $_ ; falling back to Python COM backend."
        }
    } elseif (Test-Path $DotNetExe) {
        $DefaultBackend = "dotnet"
        Write-Host "Using prebuilt $DotNetExe" -ForegroundColor Green
    } else {
        Write-Warning "dotnet SDK not found; skipping SwCadAi.DotNetBridge build (Python COM backend will be used)."
    }
}

if ([string]::IsNullOrWhiteSpace($CurtainPin)) {
    $CurtainPin = -join ((48..57) | Get-Random -Count 6 | ForEach-Object { [char]$_ })
    Write-Host "Generated Curtain PIN: $CurtainPin (save this!)" -ForegroundColor Yellow
}

function New-HexToken {
    $bytes = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return ($bytes | ForEach-Object { $_.ToString("x2") }) -join ""
}

$WorkerToken = New-HexToken
$AdminToken = New-HexToken
$PinHash = & $VenvPython -c "import sys; sys.path.insert(0, r'$KitDir'); from _lab_common import hash_pin; print(hash_pin(r'$CurtainPin'))"

$EnvContent = @"
WORKER_NAME=$WorkerName
SWD_HOST=0.0.0.0
SWD_PORT=$SwdPort
ADMIN_HOST=0.0.0.0
ADMIN_PORT=$AdminPort
SW_CAD_AI_BACKEND=$DefaultBackend
SW_CAD_AI_DOTNET_PORT=$DotNetPort
SW_CAD_AI_DOTNET_URL=http://127.0.0.1:$DotNetPort
LAB_WORKER_TOKEN=$WorkerToken
LAB_ADMIN_TOKEN=$AdminToken
CURTAIN_PIN_HASH=$PinHash
SLDWORKS_COUNT=1
COM_HUNG_THRESHOLD_SEC=90
"@

Set-Content -Path $EnvPath -Value $EnvContent -Encoding UTF8
Write-Host "Wrote credentials to $EnvPath (default backend: $DefaultBackend)" -ForegroundColor Green

$StIgnoreContent = @"
.venv
__pycache__
*.pyc
.pytest_cache
lab_worker_kit/.env
lab_worker_kit/logs
*.log
*.duckdb
~$*
.git
"@
Set-Content -Path $StIgnorePath -Value $StIgnoreContent -Encoding UTF8
Write-Host "Wrote Syncthing ignore file to $StIgnorePath" -ForegroundColor Green

$TailscaleIp = "<TAILSCALE_IP>"
try {
    $tsOut = (tailscale ip -4 2>$null | Select-Object -First 1)
    if (-not [string]::IsNullOrWhiteSpace($tsOut)) {
        $TailscaleIp = $tsOut.Trim()
    }
} catch {}

Write-Host "`n=== Laptop CLI mcp_config.json Snippet ===" -ForegroundColor Cyan
$McpSnippet = @"
{
  "mcpServers": {
    "$WorkerName-swd": {
      "url": "http://${TailscaleIp}:${SwdPort}/mcp",
      "headers": {
        "Authorization": "Bearer $WorkerToken"
      }
    },
    "$WorkerName-admin": {
      "url": "http://${TailscaleIp}:${AdminPort}/mcp",
      "headers": {
        "Authorization": "Bearer $AdminToken"
      }
    }
  }
}
"@
Write-Host $McpSnippet

Write-Host "`n=== Optional Gemini Web Quick Tunnel Command ===" -ForegroundColor Cyan
Write-Host "cloudflared tunnel --url http://127.0.0.1:$SwdPort" -ForegroundColor Yellow
Write-Host "`nSetup complete. Run .\start_lab_worker.ps1 to start services." -ForegroundColor Green
