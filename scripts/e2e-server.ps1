$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $ScriptDir
$BackendDir = Join-Path $RepoRoot "backend"
$E2EDir = Join-Path $RepoRoot "artifacts\e2e"

if (-not (Test-Path $E2EDir)) {
    New-Item -ItemType Directory -Path $E2EDir -Force | Out-Null
}

$DbPath = Join-Path $E2EDir "e2e.db"
if (Test-Path $DbPath) { Remove-Item -Force $DbPath }
if (Test-Path "$DbPath-wal") { Remove-Item -Force "$DbPath-wal" }
if (Test-Path "$DbPath-shm") { Remove-Item -Force "$DbPath-shm" }

$DbUriPath = $DbPath.Replace("\", "/")
$env:DATABASE_URL = "sqlite:///$DbUriPath"
$env:JWT_SECRET = "e2e-ephemeral-secret-" + [Guid]::NewGuid().ToString("N")
$env:AI_ENABLED = "false"
$env:AI_PROVIDER = "mock"
$env:AI_API_KEY = ""
$env:APP_ENV = "test"

if (-not $env:E2E_PASSWORD) {
    $env:E2E_PASSWORD = "E2eTestPass!2026"
}

Push-Location $BackendDir
try {
    & uv run alembic upgrade head
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & uv run python -m app.cli seed
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & uv run python -m app.cli create-user --username e2e_admin --role admin --password-env E2E_PASSWORD
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & uv run python -m app.cli create-user --username e2e_analyst --role analyst --password-env E2E_PASSWORD
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & uv run python -m app.cli create-user --username e2e_viewer --role viewer --password-env E2E_PASSWORD
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & uv run uvicorn app.main:app --host 127.0.0.1 --port 8011
} finally {
    Pop-Location
}
