# Test stop.ps1 with fake process and file operations only.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $root "backend\.venv\Scripts\python.exe"
$started = [datetime]::UtcNow
$stamp = $started.ToString("o")
function Get-Process { [pscustomobject]@{ StartTime = $started } }
function Get-CimInstance {
    [pscustomobject]@{ ExecutablePath = $exe; CommandLine = $command }
}
function Test-Path { return $true }
function Get-Content { return ($record | ConvertTo-Json) }
function Stop-Process { $calls.stopped = $true }
function Remove-Item { $calls.removed = $true }

foreach ($case in "valid","padding","missing","reused","foreign","port","root") {
    $calls = @{stopped=$false; removed=$false}
    $record = @{pid=123; host="127.0.0.1"; port=8000; start_time_utc=$stamp; repo_root=$root; marker="uvicorn app.main:app"}
    $command = '"' + $exe + '" -m uvicorn app.main:app --host 127.0.0.1 --port 8000'
    switch ($case) {
        "padding" { $command += " " }
        "missing" { $record.start_time_utc = "" }
        "reused" { $record.start_time_utc = $started.AddSeconds(-1).ToString("o") }
        "foreign" { $command = $command.Replace($exe,"C:\other\python.exe") }
        "port" { $record.port = 9000 }
        "root" { $record.repo_root = "C:\other" }
    }
    $rejected = $false
    try { & (Join-Path $PSScriptRoot "stop.ps1") }
    catch {
        if ($_.Exception.Message -notlike "Khong xac minh duoc*") { throw }
        $rejected = $true
    }
    $valid = $case -in "valid","padding"
    if ($calls.stopped -ne $valid -or $calls.removed -ne $valid -or $rejected -eq $valid) { throw "FAIL $case" }
    Write-Host "PASS $case"
}
