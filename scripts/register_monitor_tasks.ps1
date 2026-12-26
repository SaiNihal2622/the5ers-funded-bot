$py  = "C:\Program Files\Python312\python.exe"
$dir = "C:\Users\saini\.minimax-agent\projects\the5ers-funded-bot"
$monitor_sh = "wscript.exe `"$dir\scripts\run_hidden.vbs`" `"$py`" `"$dir\scripts\monitor.py`""
schtasks /create /tn "CryptoFuturesPropMonitor" /tr $monitor_sh /sc minute /mo 1 /f | Out-Null
Write-Host "Registered CryptoFuturesPropMonitor (every 1 min, hidden)"
schtasks /query /tn "CryptoFuturesPropMonitor" /fo LIST | Select-String "TaskName|Status"
