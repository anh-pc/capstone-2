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

$expectedPython = Join-Path $RepoRoot "backend\.venv\Scripts\python.exe"
$expectedArgs = "-m uvicorn app.main:app --host $($rec.host) --port $($rec.port)"
$commandPattern = '^"?' + [regex]::Escape($expectedPython) + '"?\s+' + [regex]::Escape($expectedArgs) + '$'
$startMatches = $actualStartUtc -eq $rec.start_time_utc
$cmdMatches = ($rec.repo_root -eq $RepoRoot) -and ($rec.marker -eq "uvicorn app.main:app") -and
    ($cimProc.ExecutablePath -eq $expectedPython) -and ($cmdLine.TrimEnd() -match $commandPattern)

if (-not ($startMatches -and $cmdMatches)) {
    throw "Khong xac minh duoc PID=$targetPid cua CyberImmune. Giu lai pids.json de kiem tra."
}

Stop-Process -InputObject $proc -Force
Write-Host "Da dung an toan tien trinh CyberImmune PID=$targetPid." -ForegroundColor Green
Remove-Item -LiteralPath $PidFile -Force
