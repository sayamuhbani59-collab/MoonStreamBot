# Beendet einen laufenden Stream sauber (Discord-Nachricht wird auf "beendet" gesetzt).
$App = Split-Path -Parent $MyInvocation.MyCommand.Path
$flag = Join-Path $App 'stop.flag'
$me = Join-Path $App 'server.ps1'
$ids = @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -and $_.CommandLine.Contains($me) } | ForEach-Object { [int]$_.ProcessId })
if ($ids.Count -eq 0) { Remove-Item -Force $flag -ErrorAction SilentlyContinue; return }
Set-Content -Path $flag -Value 'stop'
# genau diese Prozesse abwarten (bis 15 s), damit der Stream sich sauber abmelden kann
$end = (Get-Date).AddSeconds(15)
while ((Get-Date) -lt $end -and @($ids | Where-Object { Get-Process -Id $_ -ErrorAction SilentlyContinue }).Count -gt 0) { Start-Sleep -Milliseconds 300 }
foreach ($id in $ids) { try { Stop-Process -Id $id -Force -ErrorAction Stop } catch {} }
Remove-Item -Force $flag -ErrorAction SilentlyContinue
