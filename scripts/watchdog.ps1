# Crypto Futures Prop Bot — watchdog: restart if dead, run hidden.
# Designed to be run by a scheduled task every 2 minutes.
$match = "main\.py"  # SPECIFIC: only the bot (main.py), not dashboard/status/monitor scripts
$launcher = "C:\Users\saini\.minimax-agent\projects\the5ers-funded-bot\scripts\launcher.ps1"

$running = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.CommandLine -match $match }

if (-not $running) {
  # verify the project dir actually has main.py (sanity guard)
  if (Test-Path "C:\Users\saini\.minimax-agent\projects\the5ers-funded-bot\main.py") {
    powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File $launcher
    Add-Content "C:\Users\saini\.minimax-agent\projects\the5ers-funded-bot\logs\watchdog.log" `
      "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') restarted" 
  }
}