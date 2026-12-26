# vps_watchdog.ps1 — Self-healing watchdog for MT5 + FtmMt5Bot
$liveness = "C:\the5ers-funded-bot\data_cache\liveness.json"
$mt5 = Get-Process -Name "terminal64" -ErrorAction SilentlyContinue
if (-not $mt5) {
    $exe = Get-ChildItem "C:\Program Files\MetaTrader 5", "C:\Program Files (x86)\MetaTrader 5" -Filter "terminal64.exe" -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
    if ($exe) { Start-Process $exe; Start-Sleep -Seconds 10 }
}

$py = Get-Process -Name "python" -ErrorAction SilentlyContinue
$stale = $false
if (Test-Path $liveness) {
    $age = ((Get-Date) - (Get-Item $liveness).LastWriteTime).TotalSeconds
    if ($age -gt 180) { $stale = $true }
}
if (-not $py -or $stale) {
    Get-Process -Name "python" -ErrorAction SilentlyContinue | Stop-Process -Force
    schtasks /Run /TN FtmMt5Bot | Out-Null
}
