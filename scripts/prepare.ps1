# Laedt Build-Abhaengigkeiten, die nicht im Repo liegen (cloudflared.exe).
# Lokal einmal ausfuehren vor dem ersten PyInstaller-Build.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $here
$dst  = Join-Path $root 'resources\stream_cloudflare\cloudflared.exe'

if (Test-Path $dst) {
    Write-Host "cloudflared.exe ist schon da - uebersprungen ($dst)"
    exit 0
}

$arch = if ([Environment]::Is64BitOperatingSystem) { 'amd64' } else { '386' }
$url  = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-$arch.exe"
Write-Host "Lade cloudflared.exe von $url ..."
New-Item -ItemType Directory -Force -Path (Split-Path $dst) | Out-Null
Invoke-WebRequest -Uri $url -OutFile $dst -UseBasicParsing
Write-Host "Fertig: $dst"
