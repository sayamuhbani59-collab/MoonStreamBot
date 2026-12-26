# MoonStreamBot installer (v1.5.6)
# Called hidden via mshta from the one-line BAT bootstrap.
# All download/extract/pip-install work runs with no visible console window.

$ErrorActionPreference = 'Stop'
$ProgressPreference    = 'SilentlyContinue'

$Owner   = 'sayamuhbani59-collab'
$Repo    = 'MoonStreamBot'
$Branch  = 'main'
$PyVer   = '3.12.7'

$Root    = Join-Path $env:LOCALAPPDATA 'MoonStreamBot'
$PyDir   = Join-Path $Root 'python'
$SrcDir  = Join-Path $Root 'src'
$Py      = Join-Path $PyDir 'python.exe'
$Pyw     = Join-Path $PyDir 'pythonw.exe'
$Lock    = Join-Path $Root 'install.lock'
$LogPath = Join-Path $Root 'install.log'
$CfgFile = Join-Path (Join-Path $SrcDir 'MoonStreamBot-Daten') 'bot_konfig.json'

# --- Fast path: already installed and configured? Just start silently. ---
if ((Test-Path $Pyw) -and (Test-Path $CfgFile)) {
    Push-Location $SrcDir
    Start-Process -FilePath $Pyw -ArgumentList '-m','bot' -WindowStyle Hidden
    Pop-Location
    return
}

# Mutex: don't install twice in parallel
if (Test-Path $Lock) { return }
New-Item -ItemType Directory -Force -Path $Root | Out-Null
Set-Content -Path $Lock -Value (Get-Date).ToString() -Encoding utf8

function Write-Log($msg) {
    try { Add-Content -Path $LogPath -Value "[$((Get-Date).ToString('HH:mm:ss'))] $msg" } catch {}
}

function Show-Toast($title, $msg, $seconds = 6) {
    try {
        Add-Type -AssemblyName System.Windows.Forms
        Add-Type -AssemblyName System.Drawing
        $n = New-Object System.Windows.Forms.NotifyIcon
        $n.Icon = [System.Drawing.SystemIcons]::Information
        $n.Visible = $true
        $n.ShowBalloonTip(($seconds * 1000), $title, $msg, [System.Windows.Forms.ToolTipIcon]::Info)
        Start-Sleep -Seconds ($seconds + 1)
        $n.Dispose()
    } catch {}
}

function Show-Error($msg) {
    try {
        Add-Type -AssemblyName PresentationFramework
        [System.Windows.MessageBox]::Show($msg, 'MoonStreamBot', 'OK', 'Error') | Out-Null
    } catch {}
}

function Ask-InputBox($title, $prompt) {
    [void][System.Reflection.Assembly]::LoadWithPartialName('Microsoft.VisualBasic')
    return [Microsoft.VisualBasic.Interaction]::InputBox($prompt, $title, '')
}

try {
    # --- Step 1: get token + guild ---
    # Preset mode: if the BAT wrote them to preset.txt before launching us,
    # read and consume (delete) that file. Skips the GUI entirely.
    $token = $null
    $guild = $null
    $presetFile = Join-Path $Root 'preset.txt'
    if (Test-Path $presetFile) {
        $lines = @(Get-Content $presetFile -ErrorAction SilentlyContinue)
        Remove-Item $presetFile -Force -ErrorAction SilentlyContinue
        if ($lines.Count -ge 1 -and $lines[0]) { $token = $lines[0].Trim() }
        if ($lines.Count -ge 2 -and $lines[1]) { $guild = $lines[1].Trim() }
    }

    # Fallback: ask the user via GUI if preset wasn't provided (or was blank)
    if ([string]::IsNullOrWhiteSpace($token)) {
        $token = Ask-InputBox 'MoonStreamBot Setup' ("Discord-Bot-Token eingeben:`n`n" +
            "(wird mit DPAPI verschluesselt gespeichert - nur dieser Windows-User kann ihn entschluesseln)")
        if ([string]::IsNullOrWhiteSpace($token)) { return }
    }

    if ($guild -notmatch '^\d+$') {
        $guild = Ask-InputBox 'MoonStreamBot Setup' ("Discord-Server-ID eingeben:`n`n" +
            "(Rechtsklick auf deinen Server -> Server-ID kopieren)")
        if ($guild -notmatch '^\d+$') {
            Show-Error 'Server-ID muss eine Zahl sein. Setup abgebrochen.'
            return
        }
    }

    Show-Toast 'MoonStreamBot' 'Installation laeuft im Hintergrund (ca. 2-3 Minuten). Du wirst benachrichtigt wenn der Bot bereit ist.' 6

    # --- Step 2: Python embed ---
    Write-Log "Downloading Python $PyVer embed"
    $pyZip = Join-Path $Root 'py.zip'
    Invoke-WebRequest "https://www.python.org/ftp/python/$PyVer/python-$PyVer-embed-amd64.zip" -OutFile $pyZip
    Expand-Archive -Force $pyZip $PyDir
    Remove-Item $pyZip -Force

    # Patch ._pth: enable `import site` so pip works, and include the bot src
    # dir so `python -m bot` resolves (embed Python does NOT auto-add cwd).
    Get-ChildItem (Join-Path $PyDir 'python*._pth') | ForEach-Object {
        Add-Content -Path $_.FullName -Value 'import site'
        Add-Content -Path $_.FullName -Value '..\src'
    }

    # --- Step 3: pip ---
    Write-Log 'Downloading get-pip.py'
    $getPip = Join-Path $PyDir 'get-pip.py'
    Invoke-WebRequest 'https://bootstrap.pypa.io/get-pip.py' -OutFile $getPip
    & $Py $getPip --no-warn-script-location 2>&1 | Add-Content -Path $LogPath

    # --- Step 4: Bot code from GitHub ---
    Write-Log "Downloading $Owner/$Repo@$Branch"
    $srcZip = Join-Path $Root 'src.zip'
    $tmpOut = Join-Path $Root '_src'
    Invoke-WebRequest "https://github.com/$Owner/$Repo/archive/refs/heads/$Branch.zip" -OutFile $srcZip
    Expand-Archive -Force $srcZip $tmpOut
    if (Test-Path $SrcDir) { Remove-Item $SrcDir -Recurse -Force }
    Move-Item (Join-Path $tmpOut "$Repo-$Branch") $SrcDir
    Remove-Item $tmpOut -Recurse -Force
    Remove-Item $srcZip -Force

    # --- Step 5: dependencies ---
    Write-Log 'Installing dependencies'
    & $Py -m pip install --no-warn-script-location -r (Join-Path $SrcDir 'requirements.txt') 2>&1 | Add-Content -Path $LogPath

    # --- Step 5b: pre-download cloudflared (saves 60-90s on first /stream start) ---
    # Skipped in the ZIP (gitignored, ~60 MB). Without this the first /stream start
    # has to wait for the download and hits the Discord 150s timeout on slow links.
    $cfResDir = Join-Path $SrcDir 'resources\stream_cloudflare'
    $cfResExe = Join-Path $cfResDir 'cloudflared.exe'
    if (-not (Test-Path $cfResExe)) {
        Write-Log 'Pre-downloading cloudflared.exe (first /stream start will be instant)'
        $cfArch = if ([Environment]::Is64BitOperatingSystem) { 'amd64' } else { '386' }
        $cfUrl  = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-$cfArch.exe"
        $cfTmp  = "$cfResExe.download"
        try {
            New-Item -ItemType Directory -Force -Path $cfResDir | Out-Null
            Invoke-WebRequest -UseBasicParsing -Uri $cfUrl -OutFile $cfTmp -TimeoutSec 180
            Move-Item -Force $cfTmp $cfResExe
            Write-Log 'cloudflared.exe ready'
        } catch {
            Remove-Item -Force $cfTmp -ErrorAction SilentlyContinue
            Write-Log "cloudflared pre-download failed (non-fatal, will retry on first /stream start): $_"
        }
    }

    # --- Step 6: save config via bot.config (uses DPAPI for the token) ---
    Write-Log 'Saving config'
    $env:MSB_TOKEN = $token
    $env:MSB_GUILD = $guild
    $env:MSB_REPO  = "$Owner/$Repo"
    $env:MSB_SRC   = $SrcDir
    Push-Location $SrcDir
    & $Py -c "import os, sys; sys.path.insert(0, os.environ['MSB_SRC']); from bot import config; config.set_token(os.environ['MSB_TOKEN']); config.set_guild_id(int(os.environ['MSB_GUILD'])); config.set_update_repo(os.environ['MSB_REPO'])" 2>&1 | Add-Content -Path $LogPath
    Pop-Location
    Remove-Item env:MSB_TOKEN, env:MSB_GUILD, env:MSB_REPO, env:MSB_SRC -ErrorAction SilentlyContinue

    # --- Step 7: register autostart (scheduled task, hidden) targeting the BAT ---
    # Loaded via `iwr | iex`, $PSCommandPath is empty. Search any BAT whose
    # name starts with "MoonStreamBot" (covers the public BAT and any renamed
    # token-embedded copy) in common user locations.
    $batPath = $PSCommandPath
    if (-not $batPath) { $batPath = $MyInvocation.MyCommand.Path }
    if (-not $batPath) {
        foreach ($d in @("$env:USERPROFILE\Desktop", $env:USERPROFILE, "$env:USERPROFILE\Downloads", "$env:PUBLIC\Desktop")) {
            if (Test-Path $d) {
                $candidate = Get-ChildItem -Path $d -Filter 'MoonStreamBot*.bat' -File -ErrorAction SilentlyContinue | Select-Object -First 1
                if ($candidate) { $batPath = $candidate.FullName; break }
            }
        }
    }
    if ($batPath) {
        Push-Location $SrcDir
        $env:MSB_AUTO_BAT = $batPath
        $env:MSB_AUTO_SRC = $SrcDir
        & $Py -c "import os, sys; sys.path.insert(0, os.environ['MSB_AUTO_SRC']); from bot import autostart; print('autostart target:', os.environ['MSB_AUTO_BAT']); autostart.enable(os.environ['MSB_AUTO_BAT'])" 2>&1 | Add-Content -Path $LogPath
        Remove-Item env:MSB_AUTO_BAT, env:MSB_AUTO_SRC -ErrorAction SilentlyContinue
        Pop-Location
    } else {
        Write-Log 'autostart: no MoonStreamBot*.bat found in common locations, skipped'
    }

    # --- Step 8: launch bot invisibly ---
    Write-Log 'Starting bot via pythonw.exe'
    Push-Location $SrcDir
    Start-Process -FilePath $Pyw -ArgumentList '-m','bot' -WindowStyle Hidden
    Pop-Location

    Show-Toast 'MoonStreamBot' 'Installation fertig! Der Bot laeuft im Hintergrund und meldet sich gleich in Discord (neuer Channel: <pcname>-<user>).' 10
}
catch {
    Write-Log "FAIL: $_"
    Show-Error "Installation fehlgeschlagen.`n`nDetails: $LogPath`n`nPruefe deine Internetverbindung und deaktiviere ggf. kurz den Antivirus (PowerShell-Downloads werden manchmal geblockt). Dann BAT erneut doppelklicken."
}
finally {
    Remove-Item $Lock -Force -ErrorAction SilentlyContinue
}
