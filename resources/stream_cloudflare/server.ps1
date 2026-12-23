# Browser-Stream: startet den lokalen Server und einen Cloudflare-Quick-Tunnel.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$App = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $App
$StopFlag = Join-Path $App 'stop.flag'
$LinkFile = Join-Path $Root 'Aktueller Link.txt'
try { $Host.UI.RawUI.WindowTitle = 'Browser-Stream' } catch {}
Add-Type -AssemblyName System.Windows.Forms

# Laeuft unsichtbar: Fehler als kleines Fenster melden, sonst wuerde man nichts merken
function Show-Error([string]$text, [switch]$NoWait) {
    if ($NoWait) {
        # eigenes Mini-Fenster, damit der Stream im Hintergrund weiterlaufen kann
        $enc = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes(
            "Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.MessageBox]::Show(@'`n$text`n'@, 'Browser-Stream', 'OK', 'Warning')"))
        try { Start-Process powershell.exe -WindowStyle Hidden -ArgumentList '-NoProfile', '-EncodedCommand', $enc } catch {}
        return
    }
    try { [System.Windows.Forms.MessageBox]::Show($text, 'Browser-Stream', 'OK', 'Error') | Out-Null } catch {}
}
trap { Show-Error ("Der Stream konnte nicht gestartet werden:`n`n" + $_.Exception.Message); break }

# Nur EIN Stream gleichzeitig. Laeuft schon einer, passiert beim erneuten Doppelklick nichts
# (man sieht ja nicht, dass er laeuft) - der Link kommt nur nochmal in die Zwischenablage.
$mutex = New-Object System.Threading.Mutex($false, 'Local\BrowserStreamCloudflare')
function Get-Lock([int]$ms) { try { return $mutex.WaitOne($ms) } catch { return $true } }   # Ausnahme = alter Prozess abgestuerzt -> frei
$got = Get-Lock 0
if (-not $got -and (Test-Path $StopFlag)) { $got = Get-Lock 20000 }   # alter Stream wird gerade beendet: kurz warten
if (-not $got) {
    # Laeuft schon - nichts tun (bewusst NICHT in die Zwischenablage schreiben). Der Link steht in Discord und in "Aktueller Link.txt".
    exit
}

# Protokoll (statt schwarzem Fenster): app\letzter-start.log
try { Start-Transcript -Path (Join-Path $App 'letzter-start.log') -Force | Out-Null } catch {}

# Reste eines abgestuerzten Starts aufraeumen
& (Join-Path $App 'stop.ps1')
Remove-Item -Force $StopFlag -ErrorAction SilentlyContinue

# Einstellungen aus "Einstellungen.txt" lesen
$cfgFile = Join-Path $Root 'Einstellungen.txt'
$cfg = @{}
if (Test-Path $cfgFile) {
    foreach ($line in Get-Content $cfgFile -Encoding UTF8) {
        $t = $line.Trim()
        if (-not $t -or $t.StartsWith('#')) { continue }
        $i = $t.IndexOf('=')
        if ($i -le 0) { continue }
        $k = $t.Substring(0, $i).Trim().ToUpperInvariant()
        if ($k -in 'PASSWORT', 'DISCORD_TOKEN', 'DISCORD_SERVER', 'DISCORD_KANAL') { Set-Item "env:$k" $t.Substring($i + 1).Trim() }
        if ($k -in 'NAME', 'IP_ZEIGEN', 'DISCORD_WEBHOOK', 'STOPP_CODE') { $cfg[$k] = $t.Substring($i + 1).Trim() }
    }
}
# Fehlende neue Einstellungen einmalig ergaenzen (Stopp-Code wird zufaellig erzeugt)
try {
    $add = ''
    if (-not $cfg.ContainsKey('NAME')) { $add += "`r`n# Dein Name in der Discord-Nachricht (leer = Windows-Benutzername)`r`nNAME=`r`n" }
    if (-not $cfg.ContainsKey('IP_ZEIGEN')) { $add += "`r`n# Eigene IP-Adresse in der Discord-Nachricht zeigen (ja/nein)`r`nIP_ZEIGEN=ja`r`n" }
    if (-not $cfg.ContainsKey('STOPP_CODE')) {
        do { $code = '{0:D4}' -f (Get-Random -Minimum 0 -Maximum 10000) } while ($code -eq "$env:PASSWORT".Trim())
        $cfg['STOPP_CODE'] = $code
        $add += "`r`n# Code fuer den Knopf 'Stream beenden' in Discord - nur DU solltest ihn kennen (leer = Knopf aus)`r`nSTOPP_CODE=$code`r`n"
    }
    if ($add) { [IO.File]::AppendAllText($cfgFile, $add, (New-Object Text.UTF8Encoding $false)) }
} catch {}

function Write-Line([string]$text, [string]$color = 'Gray') { Write-Host $text -ForegroundColor $color }

Write-Host ''
Write-Line '  ==============================================' 'DarkCyan'
Write-Line '           B R O W S E R  -  S T R E A M' 'Cyan'
Write-Line '  ==============================================' 'DarkCyan'
Write-Host ''

# --- 1. cloudflared besorgen (offizielles Programm von Cloudflare, nur beim ersten Start) ---
$cf = Join-Path $App 'cloudflared.exe'
if (-not (Test-Path $cf)) {
    $arch = if ([Environment]::Is64BitOperatingSystem) { 'amd64' } else { '386' }
    $url = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-$arch.exe"
    Write-Line '  Erster Start: lade cloudflared von Cloudflare (GitHub) herunter (~60 MB)...' 'Yellow'
    $tmp = "$cf.download"
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
        if ($curl) { & $curl.Source -L --fail --progress-bar -o $tmp $url; if ($LASTEXITCODE -ne 0) { throw "curl Fehler $LASTEXITCODE" } }
        else { Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $tmp }
        Move-Item -Force $tmp $cf
        Write-Line '  cloudflared fertig geladen.' 'Green'
    } catch {
        Remove-Item -Force $tmp -ErrorAction SilentlyContinue
        Write-Line "  Download fehlgeschlagen: $($_.Exception.Message)" 'Red'
        Write-Line "  Lade die Datei manuell herunter und speichere sie als:" 'Red'
        Write-Line "  $cf" 'Red'
        Write-Line "  ($url)" 'DarkGray'
        Show-Error "cloudflared konnte nicht heruntergeladen werden ($($_.Exception.Message)).`n`nLade es hier herunter:`n$url`n`nund speichere es als:`n$cf"
        exit 1
    }
}

# Alte cloudflared-Reste aus diesem Ordner beenden
Get-Process cloudflared -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $cf } | ForEach-Object { try { $_.Kill() } catch {} }

# --- 2. Server im Speicher kompilieren und starten ---
Write-Line '  Starte Server...' 'Gray'
Add-Type -Path (Join-Path $App 'StreamServer.cs') -ReferencedAssemblies System.Web.Extensions
$port = [BrowserStream.Server]::Start((Join-Path $App 'web'), 8787)
$pw = "$env:PASSWORT".Trim()
[BrowserStream.Server]::Password = $pw
$hostUrl = "http://localhost:$port/host?key=$([BrowserStream.Server]::HostKey)"

# Discord-Bot (optional): schickt den Link automatisch in den Discord-Server
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
[BrowserStream.Discord]::Token = "$env:DISCORD_TOKEN".Trim()
[BrowserStream.Discord]::Guild = "$env:DISCORD_SERVER".Trim()
[BrowserStream.Discord]::Channel = "$env:DISCORD_KANAL".Trim()
[BrowserStream.Discord]::Password = $pw
[BrowserStream.Discord]::StateFile = Join-Path $App 'discord-letzte-nachricht.txt'
[BrowserStream.Discord]::Webhook = "$($cfg['DISCORD_WEBHOOK'])".Trim()
[BrowserStream.Server]::StopCode = "$($cfg['STOPP_CODE'])".Trim()
# Wer streamt von welchem Geraet?
$who = "$($cfg['NAME'])".Trim(); if (-not $who) { $who = $env:USERNAME }
[BrowserStream.Discord]::StreamerName = $who
try {
    $cs = Get-CimInstance Win32_ComputerSystem; $os = (Get-CimInstance Win32_OperatingSystem).Caption -replace '^Microsoft\s+', ''
    $model = (("$($cs.Manufacturer) $($cs.Model)") -replace 'System manufacturer|System Product Name|To be filled by O\.E\.M\.|Default string', '').Trim()
    [BrowserStream.Discord]::Device = "$env:COMPUTERNAME" + $(if ($model) { " ($model, $os)" } else { " ($os)" })
} catch { [BrowserStream.Discord]::Device = "$env:COMPUTERNAME" }
if ("$($cfg['IP_ZEIGEN'])".Trim() -notmatch '^(nein|no|0|aus)$') {
    try {
        $tr = (New-Object Net.WebClient).DownloadString('https://www.cloudflare.com/cdn-cgi/trace')
        if ($tr -match '(?m)^ip=(\S+)') { [BrowserStream.Discord]::Ip = $Matches[1] }
    } catch {}
}
if ([BrowserStream.Discord]::Enabled) {
    [BrowserStream.Discord]::InstallCloseHandler()
    # Wurde der letzte Stream nicht sauber beendet? Dann herausfinden warum und in Discord nachtragen.
    if ([BrowserStream.Discord]::HasStale()) {
        $hbFile = Join-Path $App 'lebenszeichen.txt'
        $last = $null
        try { $last = [datetime]::ParseExact((Get-Content $hbFile -ErrorAction Stop | Select-Object -First 1).Trim(), 'o', $null) } catch {}
        if (-not $last) { try { $last = (Get-Item ([BrowserStream.Discord]::StateFile)).LastWriteTime } catch { $last = Get-Date } }
        $boot = $null
        try { $boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime } catch {}
        if ($boot -and $boot -gt $last) {
            $ev = @()
            try { $ev = @(Get-WinEvent -FilterHashtable @{ LogName = 'System'; Id = 41, 6008, 1074; StartTime = $last.AddMinutes(-1) } -ErrorAction Stop) } catch {}
            if ($ev | Where-Object { $_.Id -in 41, 6008 }) { $reason = 'Der PC des Streamers ist ploetzlich ausgegangen (Stromausfall oder Absturz).' }
            elseif ($ev | Where-Object { $_.Id -eq 1074 }) { $reason = 'Der PC des Streamers wurde heruntergefahren oder neu gestartet.' }
            else { $reason = 'Der PC des Streamers wurde ausgeschaltet oder neu gestartet.' }
        } else {
            $reason = 'Das Stream-Programm wurde unerwartet beendet (z. B. ueber den Task-Manager).'
        }
        $reason += " Letztes Lebenszeichen: $($last.ToString('HH:mm')) Uhr."
        Write-Line "  Discord: alter Stream wird nachgetragen - $reason" 'DarkGray'
        [BrowserStream.Discord]::FinalizeStale($reason, $last)
    }
}

# --- 3. Alles automatisch im Browser starten (Edge/Chrome in eigenen, versteckten Profilen) ---
# Die Startoptionen sorgen dafuer, dass Bildschirm, Mikro und Webcam ohne Klick freigegeben werden.
function Find-Browser {
    foreach ($exe in 'msedge.exe', 'chrome.exe', 'brave.exe') {
        foreach ($root in 'HKCU:', 'HKLM:') {
            $k = "$root\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\$exe"
            try { $p = (Get-ItemProperty -Path $k -ErrorAction Stop).'(default)'; if ($p -and (Test-Path $p)) { return $p } } catch {}
        }
    }
    foreach ($p in "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe", "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
                   "$env:ProgramFiles\Google\Chrome\Application\chrome.exe", "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
                   "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") {
        if ($p -and (Test-Path $p)) { return $p }
    }
    return $null
}

$browser = Find-Browser
$profiles = Join-Path $App 'profile'
$screens = [Math]::Max(1, [Math]::Min(5, [System.Windows.Forms.Screen]::AllScreens.Count))

if (-not $browser) {
    Write-Line '  Kein Edge/Chrome gefunden - oeffne die Streamer-Seite im Standardbrowser (dort manuell teilen).' 'Yellow'
    Start-Process $hostUrl
} else {
    # Reste eines frueheren Starts beenden
    Get-CimInstance Win32_Process -Filter "Name='msedge.exe' OR Name='chrome.exe' OR Name='brave.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine.Contains($profiles) } |
        ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop } catch {} }
    Start-Sleep -Milliseconds 500

    $common = @('--no-first-run', '--no-default-browser-check', '--disable-features=msEdgeFRE', '--lang=en-US',
                '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows',
                '--disable-session-crashed-bubble', '--hide-crash-restore-bubble', '--noerrdialogs',
                '--autoplay-policy=no-user-gesture-required', '--window-size=1150,850')
    function Start-Part([string]$name, [string[]]$extra, [string]$mode) {
        $args2 = $common + @("--user-data-dir=`"$profiles\$name`"") + $extra
        $p = Start-Process -FilePath $browser -ArgumentList $args2 -PassThru -WindowStyle Hidden
        [BrowserStream.Jobs]::Add($p)          # schliesst mit dem schwarzen Fenster
        [BrowserStream.Win]::Watch($p.Id, $mode) # versteckt bzw. minimiert die Fenster
    }
    function Get-ScreenName([int]$k) { if ($screens -eq 1) { 'Entire screen' } else { "Screen $k" } }

    Write-Line "  $screens Monitor(e) gefunden. Starte automatische Freigabe..." 'Gray'
    # Hauptseite: Monitor 1 + Mikro + Webcam
    Start-Part 'main' @("--auto-select-desktop-capture-source=`"$(Get-ScreenName 1)`"", '--auto-accept-camera-and-microphone-capture', "--app=$hostUrl&auto=1&mon=1") 'hide'
    # je ein verstecktes Fenster fuer jeden weiteren Monitor
    for ($k = 2; $k -le $screens; $k++) {
        Start-Sleep -Milliseconds 700
        Start-Part "screen$k" @("--auto-select-desktop-capture-source=`"$(Get-ScreenName $k)`"", "--app=$hostUrl&capture=$k") 'hide'
    }
    # verstecktes Fenster nur fuer den Desktop-Ton
    Start-Sleep -Milliseconds 700
    Start-Part 'audio' @('--use-fake-ui-for-media-stream', "--app=$hostUrl&capture=audio") 'hide'
}

# --- 4. Tunnel starten und Link anzeigen ---
# Ist der Link von aussen erreichbar? (unser Server antwortet auf /auth mit 200 oder 401)
function Test-PublicUrl([string]$u) {
    try {
        $r = [Net.WebRequest]::Create("$u/auth?pw=")
        $r.Timeout = 8000
        $resp = $r.GetResponse(); $code = [int]$resp.StatusCode; $resp.Close()
    } catch [Net.WebException] {
        if (-not $_.Exception.Response) { return $false }
        $code = [int]$_.Exception.Response.StatusCode
    } catch { return $false }
    return ($code -eq 200 -or $code -eq 401 -or $code -eq 429)
}

$ssh = (Get-Command ssh.exe -ErrorAction SilentlyContinue).Source   # in Windows 10/11 eingebaut
$knownHosts = Join-Path $App 'known_hosts'
$tunnelKey = Join-Path $App 'tunnel_key'   # eigener Schluessel nur fuer den Ersatz-Tunnel (ohne ihn fragt ssh nach einem Passwort)
if ($ssh -and -not (Test-Path $tunnelKey)) {
    $kg = Join-Path (Split-Path $ssh) 'ssh-keygen.exe'
    try { & $kg -q -t ed25519 -N '""' -C 'browser-stream' -f $tunnelKey 2>&1 | Out-Null } catch {}
}
$script:cfPauseUntil = Get-Date      # nach einer Ablehnung fragt der Stream Cloudflare 20 min lang nicht erneut
$script:announced = $null

function Wait-TunnelUrl([int]$sec) {
    $deadline = (Get-Date).AddSeconds($sec)
    while (-not [BrowserStream.Tunnel]::Url -and (Get-Date) -lt $deadline -and [BrowserStream.Tunnel]::Running -and -not (Test-Path $StopFlag)) { Start-Sleep -Milliseconds 250 }
    return [BrowserStream.Tunnel]::Url
}

function Wait-Reachable([string]$u, [int]$sec) {
    # Erst melden, wenn der Link von aussen wirklich erreichbar ist (neue Links brauchen ein paar Sekunden)
    $ready = (Get-Date).AddSeconds($sec)
    while (-not (Test-PublicUrl $u) -and (Get-Date) -lt $ready -and [BrowserStream.Tunnel]::Running -and -not (Test-Path $StopFlag)) { Start-Sleep -Seconds 2 }
    $script:lastOk = Get-Date
}

function Publish-Link([string]$u, [string]$oldReason) {
    $script:announced = $u
    Write-Host ''
    Write-Line '  ----------------------------------------------' 'DarkGreen'
    Write-Line "   LINK FUER DEINE FREUNDE (ueber $([BrowserStream.Tunnel]::Provider)):" 'Green'
    Write-Host ''
    Write-Line "     $u" 'White'
    Write-Host ''
    if ($pw) { Write-Line "   Passwort fuer Zuschauer:  $pw" 'Yellow' } else { Write-Line '   Kein Passwort - jeder mit dem Link kann zuschauen.' 'DarkYellow' }
    Write-Line '  ----------------------------------------------' 'DarkGreen'
    $pwLine = if ($pw) { "Passwort: $pw" } else { 'Kein Passwort.' }
    try { Set-Content -Encoding UTF8 -Path $LinkFile -Value "$u`r`n$pwLine`r`n`r`n(Stand: $(Get-Date -Format 'dd.MM.yyyy HH:mm'))" } catch {}
    if ([BrowserStream.Discord]::Enabled) {
        $chan = [BrowserStream.Discord]::Announce($u, $(if ($oldReason) { $oldReason } else { $null }))
        if ($chan) { Write-Line "  Discord: Link wurde in #$chan gepostet." 'Magenta' }
        else { Write-Line "  Discord: Senden fehlgeschlagen - $([BrowserStream.Discord]::LastError)" 'Red' }
    }
    Write-Line '  Alles laeuft unsichtbar im Hintergrund. Zum Beenden: "Stream beenden.vbs" doppelklicken.' 'DarkGray'
    Write-Host ''
}

# Hat der Streamer-PC ueberhaupt Internet? (um "Internet weg" von "Link-Dienst gestoert" zu unterscheiden)
function Test-Internet {
    foreach ($t in 'https://discord.com/api/v10/gateway', 'https://www.cloudflare.com/cdn-cgi/trace') {
        try { $r = [Net.WebRequest]::Create($t); $r.Timeout = 6000; $x = $r.GetResponse(); $x.Close(); return $true }
        catch [Net.WebException] { if ($_.Exception.Response) { return $true } } catch {}
    }
    return $false
}

function Start-StreamTunnel([switch]$Renew, [string]$Reason) {
    $script:lastOk = Get-Date
    $u = $null
    if ((Get-Date) -ge $script:cfPauseUntil) {
        Write-Line '  Baue Cloudflare-Tunnel auf...' 'Gray'
        [BrowserStream.Tunnel]::Start($cf, $port, [bool]$Renew)
        $u = Wait-TunnelUrl 45
        if (-not $u) {
            Write-Line '  Cloudflare gibt keinen Link. Letzte Meldungen:' 'Yellow'
            [BrowserStream.Tunnel]::LastLines | Select-Object -Last 3 | ForEach-Object { Write-Line "    $_" 'DarkGray' }
            $script:cfPauseUntil = (Get-Date).AddMinutes(20)
        }
    }
    if (-not $u -and $ssh -and -not (Test-Path $StopFlag)) {
        Write-Line '  Nehme Ersatz-Tunnel (Pinggy, Link gilt 60 min und wird dann automatisch erneuert)...' 'Yellow'
        [BrowserStream.Tunnel]::StartPinggy($ssh, $port, $knownHosts, $tunnelKey, [bool]$Renew)
        $u = Wait-TunnelUrl 30
        if (-not $u) {
            Write-Line '  Auch Pinggy gibt keinen Link. Letzte Meldungen:' 'Red'
            [BrowserStream.Tunnel]::LastLines | Select-Object -Last 3 | ForEach-Object { Write-Line "    $_" 'DarkGray' }
        }
    }
    if (-not $u) { [BrowserStream.Tunnel]::Stop(); return $false }
    Wait-Reachable $u 60
    Publish-Link $u $Reason
    if ($Renew) {
        # Uebergabe: wer noch ueber den alten Link schaut, wird automatisch auf den neuen umgeleitet
        [BrowserStream.Server]::AnnounceMove($u)
        Start-Sleep -Seconds 15
        [BrowserStream.Tunnel]::DropOld()
    }
    return $true
}

try {
    # Kein Discord eingerichtet? Dann ein kleines Fenster zeigen, damit der Streamer den Link sieht und teilen kann.
    if (-not [BrowserStream.Discord]::Enabled) {
        try { Start-Process powershell.exe -WindowStyle Hidden -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $App 'link-fenster.ps1') } catch {}
    }
    $ok = Start-StreamTunnel
    $wie = if ([BrowserStream.Discord]::Enabled) { 'der Link kommt per Discord, sobald es klappt' } else { 'der Link erscheint im Fenster, sobald es klappt' }
    if (-not $ok) { Show-Error "Es konnte gerade kein Link erstellt werden (kein Internet?).`n`nEs wird im Hintergrund automatisch weiter versucht - $wie. Details: app\letzter-start.log" -NoWait }
    $lastCheck = Get-Date
    $fails = if ($ok) { 0 } else { 1 }
    $nextTry = (Get-Date).AddSeconds(30)
    $hbFile = Join-Path $App 'lebenszeichen.txt'
    $lastHb = [datetime]::MinValue; $lastDiscordHb = Get-Date
    $netDownSince = $null
    $resumeHandled = [BrowserStream.Discord]::LastResume
    while (-not (Test-Path $StopFlag) -and -not [BrowserStream.Server]::RemoteStop) {
        Start-Sleep -Seconds 1
        $now = Get-Date
        # Lebenszeichen: lokal (fuer die Ursachensuche nach einem Absturz) und in Discord ("zuletzt bestaetigt vor ...")
        if (($now - $lastHb).TotalSeconds -ge 30) { $lastHb = $now; try { Set-Content -Path $hbFile -Value $now.ToString('o') } catch {} }
        if (($now - $lastDiscordHb).TotalSeconds -ge 60 -and -not $netDownSince) { $lastDiscordHb = $now
            if ([BrowserStream.Discord]::Heartbeat()) { Write-Line "  [$(Get-Date -Format HH:mm:ss)] Discord: Lebenszeichen gesendet ($([BrowserStream.Server]::ViewerCount) Zuschauer)." 'DarkGray' }
            else { Write-Line "  [$(Get-Date -Format HH:mm:ss)] Discord: Lebenszeichen fehlgeschlagen - $([BrowserStream.Discord]::LastError)" 'DarkYellow' } }
        $restart = $false
        $prov = [BrowserStream.Tunnel]::Provider
        if ([BrowserStream.Discord]::LastResume -gt $resumeHandled) {
            # PC ist aus dem Ruhezustand aufgewacht: Link pruefen, neu melden bzw. neuen Tunnel holen
            $resumeHandled = [BrowserStream.Discord]::LastResume
            Write-Line "  [$(Get-Date -Format HH:mm:ss)] PC ist wieder wach." 'Yellow'
            Start-Sleep -Seconds 8
            $u = [BrowserStream.Tunnel]::Url
            if ($u -and [BrowserStream.Tunnel]::Running -and (Test-PublicUrl $u)) { Publish-Link $u $null; $script:lastOk = Get-Date }
            else { $why = 'Der PC des Streamers war im Ruhezustand.'; $restart = $true; $fails = 0 }
        } elseif (-not [BrowserStream.Tunnel]::Running) {
            $why = "Die Verbindung zu $prov ist abgebrochen."
            $restart = $true
        } elseif ([BrowserStream.Tunnel]::Url -and (([BrowserStream.Tunnel]::Provider -eq 'Pinggy' -and ((Get-Date) - [BrowserStream.Tunnel]::StartedAt).TotalMinutes -ge 55) -or (Test-Path (Join-Path $App 'renew.flag')))) {
            Remove-Item -Force (Join-Path $App 'renew.flag') -ErrorAction SilentlyContinue   # renew.flag = sofort neuen Link holen (zum Testen)
            # Pinggy-Links gelten nur 60 min: rechtzeitig einen neuen holen, Zuschauer wechseln automatisch
            Write-Line "  [$(Get-Date -Format HH:mm:ss)] Link laeuft bald ab - hole neuen Link (Zuschauer wechseln automatisch)..." 'Yellow'
            if (Start-StreamTunnel -Renew -Reason 'Pinggy-Links gelten nur 60 Minuten - automatisch erneuert. Wer schon zuschaut, klickt einfach auf "Weiterschauen".') { $fails = 0 }
            $lastCheck = Get-Date
        } elseif ([BrowserStream.Tunnel]::Url -and [BrowserStream.Tunnel]::Url -ne $script:announced) {
            # localhost.run hat die Adresse gewechselt: neuen Link melden
            $u = [BrowserStream.Tunnel]::Url
            Write-Line "  [$(Get-Date -Format HH:mm:ss)] Die Adresse hat sich geaendert." 'Yellow'
            Wait-Reachable $u 30
            Publish-Link $u 'Der Link-Dienst hat die Adresse gewechselt.'
        } elseif (((Get-Date) - $lastCheck).TotalSeconds -ge 20) {
            # Waechter: ist der Link von aussen noch erreichbar?
            $lastCheck = Get-Date
            $u = [BrowserStream.Tunnel]::Url
            if ($u -and (Test-PublicUrl $u)) {
                $script:lastOk = Get-Date
                if ($netDownSince) {
                    # Internet war weg, der Link hat es aber ueberlebt: Discord wieder auf "laeuft"
                    Write-Line "  [$(Get-Date -Format HH:mm:ss)] Internet ist wieder da, Link funktioniert weiter." 'Green'
                    $netDownSince = $null; [void][BrowserStream.Discord]::Heartbeat()
                }
            } else {
                if (-not $netDownSince -and -not (Test-Internet)) {
                    $netDownSince = Get-Date
                    Write-Line "  [$(Get-Date -Format HH:mm:ss)] Das Internet des Streamer-PCs ist weg." 'Yellow'
                }
                if (((Get-Date) - $script:lastOk).TotalSeconds -ge 60) {
                    if ($netDownSince -and -not (Test-Internet)) { $why = $null }   # ohne Internet bringt ein neuer Tunnel nichts: warten
                    else {
                        if ($netDownSince) {
                            $min = [Math]::Max(1, [Math]::Round(((Get-Date) - $netDownSince).TotalMinutes))
                            $why = "Das Internet des Streamers war ca. $min Minute(n) weg."
                        } else { $why = "Der alte Link war nicht mehr erreichbar (Stoerung bei $prov)." }
                        $restart = $true
                    }
                }
            }
        }
        if ($restart -and $fails -gt 0 -and (Get-Date) -lt $nextTry) { continue }   # Pause nach Fehlschlag abwarten
        if ($restart) {
            Write-Line "  [$(Get-Date -Format HH:mm:ss)] $why - baue Tunnel neu auf (der Link aendert sich!)..." 'Yellow'
            Start-Sleep -Seconds 2
            $ok = Start-StreamTunnel -Reason $why
            $lastCheck = Get-Date
            if ($ok) { $fails = 0; $netDownSince = $null }
            else {
                # kein Link zu bekommen (z. B. kein Internet): immer laenger warten statt die Dienste zu bombardieren
                $fails++
                $wait = [Math]::Min(600, 30 * [Math]::Pow(2, $fails - 1))
                $nextTry = (Get-Date).AddSeconds($wait)
                Write-Line "  [$(Get-Date -Format HH:mm:ss)] Neuer Versuch in $wait s." 'Yellow'
                if ($fails -eq 2) { Show-Error "Es konnte gerade kein neuer Link erstellt werden (kein Internet?).`n`nDer Stream versucht es im Hintergrund automatisch weiter und schickt den Link per Discord, sobald es klappt." -NoWait }
            }
        }
    }
} finally {
    if ([BrowserStream.Server]::RemoteStop) {
        $by = [BrowserStream.Server]::RemoteStopBy
        Write-Line "  [$(Get-Date -Format HH:mm:ss)] Stream wurde ueber den Discord-Knopf beendet." 'Yellow'
        [BrowserStream.Discord]::MarkEnded("Der Stream wurde ueber den Knopf in Discord beendet" + $(if ($by) { " (von $by)." } else { '.' }))
    }
    elseif (Test-Path $StopFlag) { [BrowserStream.Discord]::MarkEnded('Der Streamer hat den Stream beendet.') }
    else { [BrowserStream.Discord]::MarkEnded('Das Stream-Programm wurde wegen eines Fehlers beendet.') }
    Remove-Item -Force (Join-Path $App 'lebenszeichen.txt') -ErrorAction SilentlyContinue
    [BrowserStream.Tunnel]::StopAll()
    try { Set-Content -Encoding UTF8 -Path $LinkFile -Value "Der Stream ist aus.`r`nBeim naechsten Start steht hier der neue Link." } catch {}
    try { Stop-Transcript | Out-Null } catch {}
}
