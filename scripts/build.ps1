# Lokaler Build: venv -> deps -> cloudflared -> pyinstaller
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $here
Set-Location $root

if (-not (Test-Path .\.venv)) {
    Write-Host '[1/4] venv erstellen ...'
    python -m venv .venv
}
Write-Host '[2/4] venv aktivieren ...'
. .\.venv\Scripts\Activate.ps1
Write-Host '[3/4] Abhaengigkeiten installieren ...'
python -m pip install --upgrade pip | Out-Null
pip install -r requirements.txt

Write-Host '[3a/4] cloudflared.exe sicherstellen ...'
& (Join-Path $here 'prepare.ps1')

Write-Host '[4/4] PyInstaller build ...'
pyinstaller --clean --noconfirm MoonStreamBot.spec

Write-Host ''
Write-Host "Fertig: $(Join-Path $root 'dist\MoonStreamBot.exe')"
