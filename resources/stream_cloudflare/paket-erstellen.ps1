# Baut "Browser-Stream.zip" zum Weitergeben - OHNE deine Daten
# (kein Token, kein Webhook, kein Browser-Profil, keine Logs, keine Schluessel).
param([switch]$Quiet)
$ErrorActionPreference = 'Stop'
$App = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $App
function Box([string]$t, [string]$icon = 'Information') {
    if ($Quiet) { Write-Host $t; return }
    Add-Type -AssemblyName System.Windows.Forms
    [void][System.Windows.Forms.MessageBox]::Show($t, 'Browser-Stream Paket', 'OK', $icon)
}

try {
    $tmp = Join-Path $env:TEMP ("bs-paket-" + [guid]::NewGuid().ToString('N'))
    $dst = Join-Path $tmp 'Browser-Stream'
    $dstApp = Join-Path $dst 'app'
    New-Item -ItemType Directory -Force (Join-Path $dstApp 'web') | Out-Null

    # Bedien-Dateien (Wurzel)
    foreach ($f in 'Stream starten.vbs', 'Stream beenden.vbs', 'Fernsteuerung einschalten.vbs', 'Fernsteuerung ausschalten.vbs') {
        Copy-Item (Join-Path $Root $f) $dst
    }
    # Frische Vorlagen (KEINE Geheimnisse)
    Copy-Item (Join-Path $App 'vorlagen\Einstellungen.txt') (Join-Path $dst 'Einstellungen.txt')
    Copy-Item (Join-Path $App 'vorlagen\LIESMICH.txt') (Join-Path $dst 'LIESMICH.txt')
    # Programmdateien (nur das Noetige - KEIN profile, KEINE Logs/Keys, kein cloudflared)
    foreach ($f in 'StreamServer.cs', 'server.ps1', 'agent.ps1', 'stop.ps1', 'fernsteuerung-aus.ps1', 'link-fenster.ps1', 'notfall-starten.bat', 'notfall-beenden.bat') {
        Copy-Item (Join-Path $App $f) $dstApp
    }
    Copy-Item (Join-Path $App 'web\*') (Join-Path $dstApp 'web') -Recurse

    # --- Sicherheitscheck 1: keine privaten/geheimen Dateien im Paket ---
    $bad = Get-ChildItem $dst -Recurse -File | Where-Object {
        $_.Name -match '(?i)tunnel_key|known_hosts|\.log$|discord-.*\.txt|cloudflared\.exe' -or $_.FullName -match '\\profile\\'
    }
    if ($bad) { throw "Unerwartete Datei im Paket: $($bad[0].Name) - Abbruch." }

    # --- Sicherheitscheck 2: kein Token / Webhook in irgendeiner Textdatei ---
    $texts = Get-ChildItem $dst -Recurse -File | Where-Object { $_.Extension -in '.txt', '.ps1', '.vbs', '.cs', '.html', '.bat' }
    $leak = $texts | Select-String -Pattern 'MT[A-Za-z0-9_-]{22,}\.|discord(app)?\.com/api/webhooks/[0-9]' -List
    if ($leak) { throw "Moegliches Geheimnis in $($leak[0].Filename) - Abbruch." }

    $zip = Join-Path $Root 'Browser-Stream.zip'
    Remove-Item -Force $zip -ErrorAction SilentlyContinue
    Compress-Archive -Path $dst -DestinationPath $zip
    Remove-Item -Recurse -Force $tmp

    $mb = [Math]::Round((Get-Item $zip).Length / 1MB, 1)
    Box "Fertig! 'Browser-Stream.zip' ($mb MB) liegt im selben Ordner wie dieses Programm.`n`nDas ZIP enthaelt KEINE deiner Daten - kein Token, kein Webhook, kein Browser-Profil.`n`nWeitergeben, entpacken, 'Stream starten' doppelklicken."
} catch {
    Box "Das Paket konnte nicht erstellt werden:`n$($_.Exception.Message)" 'Error'
    exit 1
}
