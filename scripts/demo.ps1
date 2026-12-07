param(
    [string]$Db = "artifacts/study/hn.db",
    [int]$Port = 8000,
    [switch]$Check,
    [switch]$Build
)
$ErrorActionPreference = "Stop"
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $appPython = Join-Path (Get-Location) "venv/Scripts/python.exe"
    if (-not (Test-Path -LiteralPath $appPython)) { $appPython = "python" }
    if ($Build) {
        Push-Location frontend
        try {
            & npm.cmd run build
            if ($LASTEXITCODE -ne 0) { throw "Frontend build failed" }
        } finally { Pop-Location }
    }
    $appArgs = @("main.py", "--db", $Db, "--port", "$Port")
    if ($Check) { $appArgs += "--check" }
    & $appPython @appArgs
    if ($LASTEXITCODE -ne 0) { throw "Application exited with code $LASTEXITCODE" }
} finally { Pop-Location }
