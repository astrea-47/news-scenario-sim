# Runs the bridge and restarts it if it crashes. Stop with Ctrl+C (or end the scheduled task).
Set-Location $PSScriptRoot
while ($true) {
    python bridge.py
    Write-Host "bridge exited, restarting in 5s..."
    Start-Sleep -Seconds 5
}
