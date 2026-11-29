# Stop PocketSignalG processes without deleting data or browser profile
$targets = Get-CimInstance Win32_Process | Where-Object {
    $_.Name -eq "python.exe" -and ($_.CommandLine -match "server\.py" -or $_.CommandLine -match "pocketoption_browser\.py")
}
foreach ($p in $targets) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }
Write-Host "PocketSignalG stopped. Your database and browser profile were kept." -ForegroundColor Green
