$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $ScriptDir
$PidFile = Join-Path $RepoRoot ".run\pids.json"

if (-not (Test-Path $PidFile)) {
    Write-Host "Khong tim thay file .run\pids.json. Khong co tien trinh CyberImmune nao can dung."
    exit 0
}

$rec = Get-Content -LiteralPath $PidFile -Raw -Encoding UTF8 | ConvertFrom-Json
$targetPid = [int]$rec.pid

$proc = Get-Process -Id $targetPid -ErrorAction SilentlyContinue
if ($null -eq $proc) {
    Write-Host "Tien trinh PID=$targetPid da dung truoc do."
    Remove-Item -LiteralPath $PidFile -Force
    exit 0
}

# Verify both start_time_utc and command line match the project-created process (AC01)
$actualStartUtc = $proc.StartTime.ToUniversalTime().ToString("o")
$cimProc = Get-CimInstance Win32_Process -Filter "ProcessId = $targetPid" -ErrorAction SilentlyContinue
$cmdLine = ""
if ($null -ne $cimProc -and $null -ne $cimProc.CommandLine) {
    $cmdLine = [string]$cimProc.CommandLine
}

$startMatches = ($rec.start_time_utc -eq "") -or ($actualStartUtc -eq $rec.start_time_utc)
$cmdMatches = ($cmdLine -like "*uvicorn*") -and ($cmdLine -like "*app.main:app*")

if ($startMatches -and $cmdMatches) {
    Stop-Process -Id $targetPid -Force
    Write-Host "Da dung an toan tien trinh CyberImmune PID=$targetPid." -ForegroundColor Green
} else {
    Write-Warning "PID=$targetPid khong khop thoi diem khoi tao hoac dong lenh cua CyberImmune; bo qua de tranh dung nham tien trinh khac."
}

Remove-Item -LiteralPath $PidFile -Force
