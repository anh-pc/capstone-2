param(
    [switch]$E2E
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $ScriptDir
$BackendDir = Join-Path $RepoRoot "backend"
$FrontendDir = Join-Path $RepoRoot "frontend"

& (Join-Path $ScriptDir "test-stop.ps1")

# Force offline/mock AI during automated tests (AC22, AC38)
$env:AI_ENABLED = "false"
$env:AI_PROVIDER = "mock"
$env:AI_API_KEY = ""

Write-Host "=== 1/3. Kiem tra Backend (ruff, mypy, pytest) ===" -ForegroundColor Cyan
Push-Location $BackendDir
try {
    & uv run ruff check .
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & uv run mypy app
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & uv run pytest -q
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}

Write-Host "=== 2/3. Kiem tra Frontend (eslint, tsc, vitest, vite build) ===" -ForegroundColor Cyan
Push-Location $FrontendDir
try {
    & npm run lint
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & npx tsc --noEmit
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & npx vitest run
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & npm run build
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}

Write-Host "=== 3/3. Smoke Experiment ngoai tuyen ===" -ForegroundColor Cyan
Push-Location $BackendDir
try {
    & uv run python -m app.experiments.runner --profile smoke --suite abc --timesteps 512 --eval-episodes 3
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}

if ($E2E) {
    Write-Host "=== Chay Playwright E2E ===" -ForegroundColor Cyan
    Push-Location $FrontendDir
    try {
        & npx playwright test
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    } finally {
        Pop-Location
    }
}

Write-Host "=== Tat ca kiem thu CyberImmune deu DAT ===" -ForegroundColor Green
