# Final production check — one shot, no bash-escaping issues.
$ErrorActionPreference = "SilentlyContinue"
Write-Output "=== PROP SYSTEM FINAL CHECK $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ==="
$bots = (Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'main\.py' })
Write-Output ("BOT processes (want 1): " + @($bots).Count)
$dash = $null; try { $dash = Invoke-WebRequest -Uri http://localhost:8512/ -TimeoutSec 4 } catch {}
Write-Output ("Dashboard :8512 -> " + $(if ($dash) { "UP ($($dash.StatusCode))" } else { "DOWN" }))
$st = $null; try { $st = Invoke-RestMethod -Uri http://localhost:8513/status -TimeoutSec 4 } catch {}
if ($st) {
    Write-Output ("Status API :8513 -> UP | " + $st.instrument + " equity=$" + $st.equity + " pnl=$" + $st.pnl + " breached=" + $st.breached)
} else { Write-Output "Status API :8513 -> DOWN" }
Write-Output "Tasks:"
schtasks /query /fo LIST | Select-String "CryptoFuturesProp" | Select-String "TaskName" | ForEach-Object { Write-Output ("  " + $_) }