$ErrorActionPreference = 'Stop'
$executable = Join-Path $PSScriptRoot 'hn-downloader.exe'
$runFile = Join-Path $PSScriptRoot 'run.json'
if (Test-Path -LiteralPath $runFile) {
    $previous = Get-Content -LiteralPath $runFile -Raw | ConvertFrom-Json
    $running = Get-Process -Id $previous.pid -ErrorAction SilentlyContinue
    if ($running -and $running.Path -eq $executable -and
        $running.StartTime.ToUniversalTime().Ticks -eq [long]$previous.started_ticks) {
        Write-Output "Already running. PID: $($running.Id)"
        exit 0
    }
}
$stdout = Join-Path $PSScriptRoot 'download.log'
$stderr = Join-Path $PSScriptRoot 'download-errors.log'
$child = Start-Process -FilePath $executable -WorkingDirectory $PSScriptRoot -WindowStyle Hidden `
    -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru
$record = [ordered]@{
    pid = $child.Id
    executable = $executable
    started_utc = $child.StartTime.ToUniversalTime().ToString('o')
    started_ticks = $child.StartTime.ToUniversalTime().Ticks
    stdout = $stdout
    stderr = $stderr
}
[IO.File]::WriteAllText($runFile, ($record | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
Write-Output "Started. PID: $($child.Id)"
Write-Output "Log: $stdout"
