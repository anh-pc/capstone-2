param(
    [int]$Port = 8000,
    [string]$HostAddr = "127.0.0.1"
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $ScriptDir
$BackendDir = Join-Path $RepoRoot "backend"
$RunDir = Join-Path $RepoRoot ".run"
$LogsDir = Join-Path $RepoRoot "artifacts\logs"

if (-not (Test-Path $RunDir)) { New-Item -ItemType Directory -Path $RunDir -Force | Out-Null }
if (-not (Test-Path $LogsDir)) { New-Item -ItemType Directory -Path $LogsDir -Force | Out-Null }

# Check if port is already occupied
$busyConn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($null -ne $busyConn) {
    Write-Error "Cong $Port dang bi chiem dung (PID=$($busyConn[0].OwningProcess)). Hay chay scripts\stop.ps1 hoac chon cong khac."
    exit 1
}

$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Error "Khong tim thay moi truong Python tai '$VenvPython'. Hay chay scripts\setup.ps1 truoc."
    exit 1
}

$OutLog = Join-Path $LogsDir "backend_stdout.log"
$ErrLog = Join-Path $LogsDir "backend_stderr.log"

$argsList = @("-m", "uvicorn", "app.main:app", "--host", $HostAddr, "--port", "$Port")
$proc = Start-Process -FilePath $VenvPython -ArgumentList $argsList -WorkingDirectory $BackendDir -WindowStyle Hidden -RedirectStandardOutput $OutLog -RedirectStandardError $ErrLog -PassThru

$procInfo = Get-Process -Id $proc.Id -ErrorAction SilentlyContinue
$startTimeUtc = ""
if ($null -ne $procInfo) {
    $startTimeUtc = $procInfo.StartTime.ToUniversalTime().ToString("o")
}

$pidRecord = @{
    pid = $proc.Id
    port = $Port
    host = $HostAddr
    start_time_utc = $startTimeUtc
    marker = "uvicorn app.main:app"
    repo_root = $RepoRoot
}

$PidFile = Join-Path $RunDir "pids.json"
$pidRecord | ConvertTo-Json | Set-Content -LiteralPath $PidFile -Encoding UTF8

# Wait for /ready
$readyUrl = "http://${HostAddr}:${Port}/ready"
$isReady = $false
for ($i = 0; $i -lt 40; $i++) {
    Start-Sleep -Milliseconds 500
    try {
        $resp = Invoke-WebRequest -Uri $readyUrl -UseBasicParsing -TimeoutSec 3
        if ($resp.StatusCode -eq 200) {
            $isReady = $true
            break
        }
    } catch {
        # keep waiting
    }
    if ($proc.HasExited) {
        Write-Error "Backend da dung dot ngot (ExitCode=$($proc.ExitCode)). Xem log tai '$ErrLog'."
        exit 1
    }
}

if (-not $isReady) {
    Write-Error "Backend chua san sang tai $readyUrl sau 20 giay. Xem log tai '$ErrLog'."
    exit 1
}

Write-Host "CyberImmune dang chay (PID=$($proc.Id)) tai http://${HostAddr}:${Port}" -ForegroundColor Green
Write-Host "OpenAPI Docs: http://${HostAddr}:${Port}/docs"
