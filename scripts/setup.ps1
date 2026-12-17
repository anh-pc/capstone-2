param(
    [switch]$WithE2E
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $ScriptDir
$BackendDir = Join-Path $RepoRoot "backend"
$FrontendDir = Join-Path $RepoRoot "frontend"

Write-Host "=== CyberImmune Setup (Windows PowerShell 5.1) ===" -ForegroundColor Cyan
Write-Host "Thu muc du an: $RepoRoot"

# 1. Check required tools
foreach ($cmd in @("uv", "node", "npm")) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
        Write-Error "Khong tim thay lenh '$cmd'. Vui long cai dat $cmd va thu lai."
        exit 1
    }
}

$uvVer = (& uv --version)
$nodeVer = (& node --version)
$npmVer = (& npm --version)
Write-Host "Phien ban cong cu: $uvVer | Node $nodeVer | npm $npmVer"

# 2. Check free disk space (>= 5 GB on repo drive)
$driveLetter = (Split-Path -Qualifier $RepoRoot).TrimEnd(":")
$driveInfo = Get-PSDrive -Name $driveLetter -ErrorAction SilentlyContinue
if ($null -ne $driveInfo) {
    $freeGB = [math]::Round($driveInfo.Free / 1GB, 2)
    Write-Host "Dung luong trong o ${driveLetter}: $freeGB GiB"
    if ($freeGB -lt 5) {
        Write-Error "O dia $driveLetter con duoi 5 GiB ($freeGB GiB). Can it nhat 5 GiB."
        exit 1
    }
}

# 3. Ensure .env exists (never overwrite existing .env, generate random JWT_SECRET)
$EnvFile = Join-Path $RepoRoot ".env"
$EnvExample = Join-Path $RepoRoot ".env.example"
if (-not (Test-Path $EnvFile)) {
    $rawEnv = Get-Content -LiteralPath $EnvExample -Raw -Encoding UTF8
    $randBytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($randBytes)
    $jwtSecret = [Convert]::ToBase64String($randBytes)
    $rawEnv = $rawEnv.Replace("CHANGE_ME_GENERATE_RANDOM_SECRET", $jwtSecret)
    [System.IO.File]::WriteAllText($EnvFile, $rawEnv, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host "Da tao file .env cuc bo voi JWT_SECRET ngau nhien (AI_ENABLED=false)." -ForegroundColor Green
} else {
    Write-Host "Giu nguyen file .env hien co."
}

# 4. Install Python 3.11 (if missing) and sync backend dependencies
Push-Location $BackendDir
try {
    Write-Host "Dang kiem tra Python 3.11 va dong bo phu thuoc backend (uv sync)..."
    & uv python find 3.11 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        & uv python install 3.11
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }

    & uv sync --python 3.11 --link-mode=copy
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host "Dang chay migration DB (Alembic) va seed idempotent..."
    & uv run alembic upgrade head
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & uv run python -m app.cli seed
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}

# 5. Install frontend dependencies and build production bundle
Push-Location $FrontendDir
try {
    Write-Host "Dang cai dat phu thuoc frontend (npm ci) va build production..."
    if (Test-Path (Join-Path $FrontendDir "package-lock.json")) {
        & npm ci
    } else {
        & npm install
    }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & npm run build
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    if ($WithE2E) {
        Write-Host "Dang cai dat trinh duyet Playwright Chromium cho E2E..."
        & npx playwright install chromium
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "=== Cai dat CyberImmune thanh cong! ===" -ForegroundColor Green
Write-Host "Buoc tiep theo:"
Write-Host "  1) Tao tai khoan local (3 vai tro admin/analyst/viewer):"
Write-Host "     powershell -ExecutionPolicy Bypass -File scripts\create-user.ps1 -Username admin1 -Role admin"
Write-Host "     powershell -ExecutionPolicy Bypass -File scripts\create-user.ps1 -Username analyst1 -Role analyst"
Write-Host "     powershell -ExecutionPolicy Bypass -File scripts\create-user.ps1 -Username viewer1 -Role viewer"
Write-Host "  2) Khoi chay ung dung: powershell -ExecutionPolicy Bypass -File scripts\start.ps1"
