# Single supervisor for BOTH the dashboard (:8512) and status API (:8513).
# Runs every 2 min via scheduled task. Starts each if its port is down.
$py = 'C:\Program Files\Python312\python.exe'
$dir = 'C:\Users\saini\.minimax-agent\projects\the5ers-funded-bot'

function Port-Up($port) {
  try { $c = New-Object Net.Sockets.TcpClient; $c.Connect('127.0.0.1', $port); $c.Close(); return $true }
  catch { return $false }
}

# dashboard
if (-not (Port-Up 8512)) {
  Start-Process -FilePath $py -ArgumentList '-u','scripts\live_dashboard.py' -WorkingDirectory $dir -WindowStyle Hidden
}
# status API
if (-not (Port-Up 8513)) {
  Start-Process -FilePath $py -ArgumentList '-u','scripts\status_api.py' -WorkingDirectory $dir -WindowStyle Hidden
}
