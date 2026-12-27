param(
    [int]$Port = 8000,
    [switch]$NoBrowser,
    [switch]$Empty
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $ScriptDir
$BackendDir = Join-Path $RepoRoot "backend"
$DemoDir = Join-Path $RepoRoot "artifacts\demo"

if (-not (Test-Path $DemoDir)) { New-Item -ItemType Directory -Path $DemoDir -Force | Out-Null }

# Stop existing managed instance if running
& (Join-Path $ScriptDir "stop.ps1")

$DemoDb = Join-Path $DemoDir "demo.db"
if (Test-Path $DemoDb) { Remove-Item -Force $DemoDb }
if (Test-Path "$DemoDb-wal") { Remove-Item -Force "$DemoDb-wal" }
if (Test-Path "$DemoDb-shm") { Remove-Item -Force "$DemoDb-shm" }

$DbUriPath = $DemoDb.Replace("\", "/")
$env:DATABASE_URL = "sqlite:///$DbUriPath"
$env:AI_ENABLED = "false"
$env:AI_PROVIDER = "mock"
$env:AI_API_KEY = ""

# Generate random one-time demo passwords (NEVER saved to repo)
function New-RandomPassword {
    $bytes = New-Object byte[] 9
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    return "Demo!" + [Convert]::ToBase64String($bytes).Replace("+", "A").Replace("/", "B").Replace("=", "")
}

$env:DEMO_ADMIN_PW = New-RandomPassword
$env:DEMO_ANALYST_PW = New-RandomPassword
$env:DEMO_VIEWER_PW = New-RandomPassword

Push-Location $BackendDir
try {
    & uv run alembic upgrade head
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & uv run python -m app.cli seed
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & uv run python -m app.cli create-user --username demo_admin --role admin --password-env DEMO_ADMIN_PW
    & uv run python -m app.cli create-user --username demo_analyst --role analyst --password-env DEMO_ANALYST_PW
    & uv run python -m app.cli create-user --username demo_viewer --role viewer --password-env DEMO_VIEWER_PW

    if (-not $Empty) {
        & uv run python -m app.cli seed-demo
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
} finally {
    Pop-Location
}

& (Join-Path $ScriptDir "start.ps1") -Port $Port
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
Write-Host "=== MOI TRUONG DEMO SACH DA SAN SANG (Simulation) ===" -ForegroundColor Green
Write-Host "URL: http://127.0.0.1:$Port"
Write-Host "CSDL rieng: $DemoDb"
Write-Host "Tai khoan demo tam thoi (chi in 1 lan, khong luu vao repo):"
Write-Host "  Admin   : demo_admin   / $env:DEMO_ADMIN_PW"
Write-Host "  Analyst : demo_analyst / $env:DEMO_ANALYST_PW"
Write-Host "  Viewer  : demo_viewer  / $env:DEMO_VIEWER_PW"
Write-Host "Huong dan demo 7 phut: $(Join-Path $RepoRoot 'docs\DEMO.md')"
Write-Host "Dung demo: powershell -ExecutionPolicy Bypass -File scripts\stop.ps1"

$env:DEMO_ADMIN_PW = $null
$env:DEMO_ANALYST_PW = $null
$env:DEMO_VIEWER_PW = $null

if (-not $NoBrowser) {
    Start-Process "http://127.0.0.1:$Port"
}
