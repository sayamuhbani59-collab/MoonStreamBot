# Schaltet die Fernsteuerung aus: Agent beenden und Autostart entfernen.
$ErrorActionPreference = 'SilentlyContinue'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -like '*stream cloudflare\app\agent.ps1*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Remove-Item (Join-Path ([Environment]::GetFolderPath('Startup')) 'Browser-Stream Fernsteuerung.vbs') -Force -ErrorAction SilentlyContinue
Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.MessageBox]::Show('Die Fernsteuerung ist aus. Der Bot geht offline und startet nicht mehr automatisch mit Windows.', 'Browser-Stream', 'OK', 'Information') | Out-Null
