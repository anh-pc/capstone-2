param(
    [Parameter(Mandatory = $true)][string]$Username,
    [Parameter(Mandatory = $true)][ValidateSet("viewer", "analyst", "admin")][string]$Role,
    [string]$PasswordEnv = ""
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $ScriptDir
$BackendDir = Join-Path $RepoRoot "backend"

Push-Location $BackendDir
try {
    if ($PasswordEnv -ne "") {
        & uv run python -m app.cli create-user --username $Username --role $Role --password-env $PasswordEnv
    } else {
        & uv run python -m app.cli create-user --username $Username --role $Role
    }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
