# Starts the bridge automatically (hidden) each time you log in to Windows.
# Remove later with: Unregister-ScheduledTask -TaskName ClaudeTelegramBridge -Confirm:$false
$script = Join-Path $PSScriptRoot "start.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`""
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit 0
Register-ScheduledTask -TaskName "ClaudeTelegramBridge" -Action $action -Trigger $trigger `
    -Settings $settings -Description "Telegram -> Claude Code bridge" -Force
Write-Host "Installed. It starts at next login; start now with: Start-ScheduledTask -TaskName ClaudeTelegramBridge"
