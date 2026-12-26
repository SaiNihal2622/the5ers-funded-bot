# Register futures prop bot system tasks (all hidden via run_hidden.vbs).
$dir = "C:\Users\saini\.minimax-agent\projects\the5ers-funded-bot"
$vbs = "$dir\scripts\run_hidden.vbs"
$py = "C:\Program Files\Python312\python.exe"

function New-HiddenTask($name, $script, $intervalMin, $durationDays) {
  $arg = "`"$vbs`" `"$py`" `"$dir\scripts\$script`""
  $action = New-ScheduledTaskAction -Execute "wscript.exe" -Argument $arg
  $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) `
    -RepetitionInterval (New-TimeSpan -Minutes $intervalMin) `
    -RepetitionDuration (New-TimeSpan -Days $durationDays)
  $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
  Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger `
    -Settings $settings -Force | Out-Null
  Write-Output "Registered $name (every ${intervalMin} min, hidden)"
}

New-HiddenTask "CryptoFuturesPropSelfAudit" "self_audit.py" 15 3650
New-HiddenTask "CryptoFuturesPropSelfTune" "self_tune.py" 360 3650
New-HiddenTask "CryptoFuturesPropDailyReport" "daily_report.py" 1440 3650