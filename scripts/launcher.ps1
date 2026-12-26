# Crypto Futures Prop Bot — launcher (hidden, no console window).
$py = "C:\Program Files\Python312\python.exe"
$dir = "C:\Users\saini\.minimax-agent\projects\the5ers-funded-bot"
$main = Join-Path $dir "main.py"
$out = Join-Path $dir "logs\bot_stdout.log"
$err = Join-Path $dir "logs\bot_stderr.log"
Start-Process -FilePath $py -ArgumentList '-u', $main -WorkingDirectory $dir `
  -WindowStyle Hidden -RedirectStandardOutput $out -RedirectStandardError $err