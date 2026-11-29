# PocketSignalG local launcher
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$python = (Get-Command python).Source
$serverListener = Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue
$bridge = Get-CimInstance Win32_Process | Where-Object {
    $_.Name -eq "python.exe" -and $_.CommandLine -match "pocketoption_browser\.py"
}
if (-not $serverListener) {
    Start-Process -FilePath $python -ArgumentList "server.py" -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $root "server.log") -RedirectStandardError (Join-Path $root "server-error.log")
}
Start-Sleep -Seconds 2
if (-not $bridge) {
    Start-Process -FilePath $python -ArgumentList "pocketoption_browser.py" -WorkingDirectory $root -WindowStyle Normal -RedirectStandardOutput (Join-Path $root "bridge.log") -RedirectStandardError (Join-Path $root "bridge-error.log")
}
Start-Sleep -Seconds 2
Start-Process "http://127.0.0.1:8765"
Write-Host "PocketSignalG dashboard: http://127.0.0.1:8765" -ForegroundColor Green
Write-Host "Log in to Pocket Option manually in the Playwright Edge window. Select the same pair and 1M timeframe." -ForegroundColor Yellow
