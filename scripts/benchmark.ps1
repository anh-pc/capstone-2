param(
    [int]$EvalEpisodes = 1000,
    [int]$SmokeTimesteps = 1024
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $ScriptDir
$BackendDir = Join-Path $RepoRoot "backend"
$BenchDir = Join-Path $RepoRoot "artifacts\benchmarks"
if (-not (Test-Path $BenchDir)) { New-Item -ItemType Directory -Path $BenchDir -Force | Out-Null }

$env:AI_ENABLED = "false"
$env:AI_PROVIDER = "mock"
$env:AI_API_KEY = ""

$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1 Name, NumberOfCores, NumberOfLogicalProcessors
$cs = Get-CimInstance Win32_ComputerSystem | Select-Object -First 1 Manufacturer, Model, TotalPhysicalMemory
$ramGB = [math]::Round($cs.TotalPhysicalMemory / 1GB, 2)

Write-Host "=== CyberImmune Resource Benchmark ===" -ForegroundColor Cyan
Write-Host "May do: $($cs.Manufacturer) $($cs.Model) | CPU: $($cpu.Name) ($($cpu.NumberOfCores)C/$($cpu.NumberOfLogicalProcessors)T) | RAM: $ramGB GiB"

Push-Location $BackendDir
try {
    # 1. Smoke training timing + peak RSS via Python psutil wrapper
    Write-Host "1/2. Chay smoke training ($SmokeTimesteps timesteps)..."
    $swTrain = [System.Diagnostics.Stopwatch]::StartNew()
    $trainJson = & uv run python -m app.cli train --profile smoke --timesteps $SmokeTimesteps
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $swTrain.Stop()
    $trainSec = [math]::Round($swTrain.Elapsed.TotalSeconds, 3)

    # 2. Standalone 1000-episode evaluation benchmark (AC19, AC40)
    Write-Host "2/2. Chay danh gia doc lap $EvalEpisodes episodes..."
    $swEval = [System.Diagnostics.Stopwatch]::StartNew()
    $evalJson = & uv run python -m app.cli eval --episodes $EvalEpisodes --max-ticks 20
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $swEval.Stop()
    $evalSec = [math]::Round($swEval.Elapsed.TotalSeconds, 3)
} finally {
    Pop-Location
}

# Measure disk sizes of .venv and artifacts
function Get-FolderSizeMB([string]$Path) {
    if (-not (Test-Path $Path)) { return 0 }
    $sum = (Get-ChildItem -LiteralPath $Path -Recurse -File -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum).Sum
    if ($null -eq $sum) { return 0 }
    return [math]::Round($sum / 1MB, 2)
}

$venvMB = Get-FolderSizeMB (Join-Path $BackendDir ".venv")
$artifactsMB = Get-FolderSizeMB (Join-Path $RepoRoot "artifacts")
$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$outPath = Join-Path $BenchDir "benchmark_${stamp}.json"

$report = @{
    timestamp_utc = (Get-Date).ToUniversalTime().ToString("o")
    machine = @{
        manufacturer = $cs.Manufacturer
        model = $cs.Model
        cpu_name = $cpu.Name
        cores = $cpu.NumberOfCores
        logical_processors = $cpu.NumberOfLogicalProcessors
        ram_gib = $ramGB
    }
    smoke_train = @{
        timesteps = $SmokeTimesteps
        wall_seconds = $trainSec
        approx_steps_per_sec = [math]::Round($SmokeTimesteps / [math]::Max(0.1, $trainSec), 2)
    }
    eval_benchmark = @{
        episodes = $EvalEpisodes
        wall_seconds = $evalSec
        episodes_per_sec = [math]::Round($EvalEpisodes / [math]::Max(0.1, $evalSec), 2)
    }
    disk_usage_mb = @{
        backend_venv_mb = $venvMB
        artifacts_mb = $artifactsMB
    }
}

$report | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $outPath -Encoding UTF8
Write-Host "Da luu ket qua benchmark tai: $outPath" -ForegroundColor Green
Get-Content -LiteralPath $outPath
