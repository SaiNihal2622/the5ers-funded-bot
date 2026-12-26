' run_hidden.vbs — launch a PowerShell script with NO console window.
' wscript.exe runs this; it never creates a console, so no System32 window
' flashes on screen. Usage:
'   wscript.exe "C:\...\scripts\run_hidden.vbs" "C:\...\watchdog.ps1"
Set args = WScript.Arguments
If args.Count < 1 Then WScript.Quit 1
Set WshShell = CreateObject("WScript.Shell")
cmd = "powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & args(0) & """"
' 0 = hidden window, False = don't wait
WshShell.Run cmd, 0, False
