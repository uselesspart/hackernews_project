$ErrorActionPreference = 'Stop'
$runFile = Join-Path $PSScriptRoot 'run.json'
if (-not (Test-Path -LiteralPath $runFile)) { Write-Output 'Not running'; exit 0 }
$record = Get-Content -LiteralPath $runFile -Raw | ConvertFrom-Json
$running = Get-Process -Id $record.pid -ErrorAction SilentlyContinue
if (-not $running) { Write-Output 'Not running'; exit 0 }
$expected = Join-Path $PSScriptRoot 'hn-downloader.exe'
if ($running.Path -ne $expected -or
    $running.StartTime.ToUniversalTime().Ticks -ne [long]$record.started_ticks) {
    throw 'Saved PID belongs to another process; nothing was stopped'
}
# SQLite transactions survive process termination; the OS releases the download lock.
Stop-Process -Id $running.Id
if (-not $running.WaitForExit(10000)) { throw 'Downloader did not stop in time' }
Write-Output 'Stopped. Run start.cmd to continue from the saved queue.'
