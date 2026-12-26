# Register the Crypto Futures Prop Bot watchdog scheduled task (hidden).
$action = New-ScheduledTaskAction -Execute "wscript.exe" -Argument "`"C:\Users\saini\.minimax-agent\projects\the5ers-funded-bot\scripts\run_hidden.vbs`" `"C:\Users\saini\.minimax-agent\projects\the5ers-funded-bot\scripts\watchdog.ps1`""
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 2) -RepetitionDuration (New-TimeSpan -Days 3650)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskName "CryptoFuturesPropWatchdog" -Action $action -Trigger $trigger -Settings $settings -Force
Write-Output "Registered CryptoFuturesPropWatchdog (every 2 min, hidden)"