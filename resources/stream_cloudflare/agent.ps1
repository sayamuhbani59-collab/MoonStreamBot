# Browser-Stream: immer-laufender Bot ("Fernsteuerung").
# Haelt den Discord-Bot online und reagiert auf die Knoepfe "Stream starten" / "Stream beenden".
# Startet NICHT dauernd einen Stream - erst wenn jemand in Discord auf den Knopf drueckt.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$App = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $App
$StopFlag = Join-Path $App 'stop.flag'
$LinkFile = Join-Path $Root 'Aktueller Link.txt'
Add-Type -AssemblyName System.Windows.Forms

function Show-Error([string]$text) {
    $enc = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes(
        "Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.MessageBox]::Show(@'`n$text`n'@, 'Browser-Stream Fernsteuerung', 'OK', 'Warning')"))
    try { Start-Process powershell.exe -WindowStyle Hidden -ArgumentList '-NoProfile', '-EncodedCommand', $enc } catch {}
}
trap { Show-Error ("Die Fernsteuerung konnte nicht starten:`n`n" + $_.Exception.Message); break }

# Nur EIN Agent gleichzeitig.
$mutex = New-Object System.Threading.Mutex($false, 'Local\BrowserStreamAgent')
try { $got = $mutex.WaitOne(0) } catch { $got = $true }
if (-not $got) { exit }

try { Start-Transcript -Path (Join-Path $App 'fernsteuerung.log') -Force | Out-Null } catch {}
function Write-Line([string]$t, [string]$c = 'Gray') { Write-Host "[$(Get-Date -Format HH:mm:ss)] $t" -ForegroundColor $c }

# --- Einstellungen lesen ---
$cfg = @{}
foreach ($line in Get-Content (Join-Path $Root 'Einstellungen.txt') -Encoding UTF8) {
    $t = $line.Trim(); $i = $t.IndexOf('=')
    if ($t -and -not $t.StartsWith('#') -and $i -gt 0) { $cfg[$t.Substring(0, $i).Trim().ToUpperInvariant()] = $t.Substring($i + 1).Trim() }
}
$token = "$($cfg['DISCORD_TOKEN'])".Trim()
$guild = "$($cfg['DISCORD_SERVER'])".Trim()
$stopCode = "$($cfg['STOPP_CODE'])".Trim()
# Wer streamt, von welchem Geraet? (gleiche Erkennung wie beim Stream selbst)
$who = "$($cfg['NAME'])".Trim(); if (-not $who) { $who = $env:USERNAME }
try {
    $cs = Get-CimInstance Win32_ComputerSystem; $os = (Get-CimInstance Win32_OperatingSystem).Caption -replace '^Microsoft\s+', ''
    $model = (("$($cs.Manufacturer) $($cs.Model)") -replace 'System manufacturer|System Product Name|To be filled by O\.E\.M\.|Default string', '').Trim()
    $device = "$env:COMPUTERNAME" + $(if ($model) { " ($model, $os)" } else { " ($os)" })
} catch { $device = "$env:COMPUTERNAME" }
if (-not $token -or -not $guild) {
    Show-Error "Die Fernsteuerung braucht einen Discord-Bot. In Einstellungen.txt fehlen DISCORD_TOKEN oder DISCORD_SERVER.`n`n(Ueber einen Webhook allein geht die Fernsteuerung nicht - die Knoepfe brauchen den Bot.)"
    exit 1
}

# KEIN Autostart: nichts im Autostart-Ordner anlegen (damit nichts im Task-Manager steht).
# Einen frueher angelegten Eintrag entfernen wir hier automatisch - so ist es auf jedem Geraet sauber.
try {
    $lnk = Join-Path ([Environment]::GetFolderPath('Startup')) 'Browser-Stream Fernsteuerung.vbs'
    if (Test-Path $lnk) { Remove-Item $lnk -Force; Write-Line "Alten Autostart-Eintrag entfernt (nichts mehr im Task-Manager)." 'Green' }
} catch {}

# --- Server-Klassen laden und Bot online bringen ---
Add-Type -Path (Join-Path $App 'StreamServer.cs') -ReferencedAssemblies System.Web.Extensions
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
[BrowserStream.Discord]::Token = $token
[BrowserStream.Discord]::Guild = $guild
[BrowserStream.Discord]::Channel = "$($cfg['DISCORD_KANAL'])".Trim()
[BrowserStream.Discord]::ControlStateFile = Join-Path $App 'discord-steuerung.txt'

Write-Line "Verbinde den Bot mit Discord..." 'Cyan'
[BrowserStream.Bot]::Start($token)

# Laeuft gerade ein Stream? (eigener server.ps1-Prozess)
function Test-StreamRunning {
    try { return @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -like '*stream cloudflare\app\server.ps1*' }).Count -gt 0 } catch { return $false }
}
function Get-Link { try { $l = @(Get-Content $LinkFile -ErrorAction Stop)[0]; if ($l -like 'https://*') { return $l } } catch {}; return '' }
# Namen bei jeder Aktualisierung frisch lesen, damit die Steuerung denselben Namen zeigt wie der Stream
function Get-Who {
    try {
        foreach ($line in Get-Content (Join-Path $Root 'Einstellungen.txt') -Encoding UTF8) {
            $t = $line.Trim()
            if ($t -and -not $t.StartsWith('#') -and $t.ToUpperInvariant().StartsWith('NAME=')) {
                $v = $t.Substring(5).Trim(); if ($v) { return $v }
            }
        }
    } catch {}
    return $env:USERNAME
}

# Steuer-Nachricht auf dem neuesten Stand halten (nur bei Aenderung neu senden)
# Emoji ueber Codepunkte, damit diese Datei reines ASCII bleibt (PS 5.1 liest das zuverlaessig)
$RED = [Char]::ConvertFromUtf32(0x1F534); $GREEN = [Char]::ConvertFromUtf32(0x1F7E2)
$PERSON = [Char]::ConvertFromUtf32(0x1F464); $PC = [Char]::ConvertFromUtf32(0x1F4BB)
$lastStatus = ''
function Update-Control {
    $running = Test-StreamRunning
    $script:who = Get-Who
    $wer = "$PERSON **Streamer:** $script:who`n$PC **Geraet:** $script:device`n`n"
    if ($running) {
        $link = Get-Link
        $status = if ($link) { "$wer$RED **Laeuft gerade.** Zuschauen: $link`n`nMit dem roten Knopf unten kannst du den Stream beenden." }
                  else { "$wer$RED **Stream startet gerade...** gleich kommt der Link." }
    } else {
        $status = "$wer$GREEN **Bereit.** Druecke **Stream starten**, dann geht der Stream auf dem PC von $script:who an - der Streamer muss nichts tun.`n`n_Geht nur, wenn dieser Bot online (gruen) ist, also der PC des Streamers laeuft._"
    }
    if ($status -ne $script:lastStatus) {
        [BrowserStream.Discord]::SetControl($status)
        if ([BrowserStream.Discord]::LastError) { Write-Line "Steuer-Nachricht: $([BrowserStream.Discord]::LastError)" 'DarkYellow' }
        else { $script:lastStatus = $status }
    }
}

# Auf "online" warten, dann die Steuer-Nachricht posten
$end = (Get-Date).AddSeconds(30)
while (-not [BrowserStream.Bot]::Online -and (Get-Date) -lt $end) { Start-Sleep -Milliseconds 500 }
if ([BrowserStream.Bot]::Online) { Write-Line "Bot ist online als '$([BrowserStream.Bot]::Name)'." 'Green' }
else { Write-Line "Bot noch nicht online - versuche es weiter im Hintergrund." 'DarkYellow' }
Update-Control

# --- Hauptschleife: Knopf-Befehle abarbeiten, Status pflegen ---
$lastControl = Get-Date
try {
    while ($true) {
        Start-Sleep -Milliseconds 700
        $cmd = [BrowserStream.Bot]::NextCommand()
        if ($cmd) {
            $action = $cmd[0]; $who = $cmd[1]
            if ($action -eq 'start') {
                if (Test-StreamRunning) { Write-Line "'$who' hat Start gedrueckt - Stream laeuft schon." 'DarkGray' }
                else {
                    Write-Line "'$who' startet den Stream ueber Discord." 'Green'
                    Start-Process wscript.exe -ArgumentList "`"$(Join-Path $Root 'Stream starten.vbs')`""
                }
            } elseif ($action -eq 'stop') {
                if (-not (Test-StreamRunning)) { Write-Line "'$who' hat Beenden gedrueckt - es laeuft gerade kein Stream." 'DarkGray' }
                else {
                    Write-Line "'$who' beendet den Stream ueber Discord." 'Yellow'
                    $done = $false
                    if ($stopCode) {
                        try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 8 -Uri ("http://localhost:8787/stopnow?code=$([Uri]::EscapeDataString($stopCode))&n=$([Uri]::EscapeDataString($who))"); $done = ($r.StatusCode -eq 200) } catch {}
                    }
                    if (-not $done) { try { Set-Content -Path $StopFlag -Value 'stop' } catch {} }   # Rueckfall: Stopp-Datei
                }
            }
            Start-Sleep -Seconds 2
            Update-Control
            $lastControl = Get-Date
        }
        # alle 10 s Status nachfuehren (Stream von selbst zu Ende, manuell gestartet, Link gewechselt)
        if (((Get-Date) - $lastControl).TotalSeconds -ge 10) { Update-Control; $lastControl = Get-Date }
    }
} finally {
    [BrowserStream.Bot]::Shutdown()
    try { Stop-Transcript | Out-Null } catch {}
    $mutex.ReleaseMutex()
}
