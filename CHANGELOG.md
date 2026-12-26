# Changelog

Alle wichtigen Änderungen an diesem Projekt. Das Format folgt
[Keep a Changelog](https://keepachangelog.com/) und [SemVer](https://semver.org/).

## [1.5.6] - 2026-12-26

### Behoben
- **`/stream start` schlug mit "no link after 90 s" fehl.** Beim ersten
  Start muss `server.ps1` `cloudflared.exe` (~60 MB) von GitHub laden;
  auf normalen Leitungen uebersteigt das zusammen mit Tunnel-Aufbau
  die 90-Sekunden-Discord-Wartezeit. Zwei Fixes:
  - `install.ps1` zieht `cloudflared.exe` jetzt direkt waehrend der
    Installation vor (`Step 5b`), schreibt es nach
    `src\resources\stream_cloudflare\` und spart damit beim ersten
    `/stream start` die Download-Wartezeit komplett.
  - Der Discord-Timeout in `/stream start` ist von 90 s auf 150 s
    erhoeht — Reserve fuer langsame Leitungen oder fuer
    Cloudflare-Tunnels, die laenger zum Verbinden brauchen.

### Verifiziert
- Manueller Lauf von `server.ps1` auf diesem PC produziert nach
  cloudflared-Download einen Link
  (`https://*.trycloudflare.com`) innerhalb von ~70 s, Streamer-Seite,
  Monitor-Capture und Desktop-Audio verbinden sich fehlerfrei.

## [1.5.5] - 2026-12-26

### Behoben
- **Bot startete nach Install nicht (`No module named bot`).** Python-
  Embed-Distribution verwendet ein striktes `._pth`, das das aktuelle
  Verzeichnis NICHT automatisch zu `sys.path` hinzufuegt. Dadurch
  fand `python -m bot` das Package im `src/` neben `python/` nicht.
  `install.ps1` schreibt jetzt `..\src` in die `._pth`, so dass das
  Bot-Modul garantiert gefunden wird, egal von wo gestartet.
- **Autostart-Task wurde oft nicht erstellt.** Alte Suche nach dem
  BAT-Launcher ging nur fuer die exakte Datei `MoonStreamBot.bat`.
  Jetzt sucht sie `MoonStreamBot*.bat` in Desktop, Home, Downloads,
  Public-Desktop — findet also auch umbenannte Kopien wie
  `MoonStreamBot-mit-Token.bat`.

### Verifiziert
- End-to-end-Installation auf einem frischen Verzeichnis durchlaufen:
  Python 3.12.7 Embed, pip, Repo + requirements.txt, Config via DPAPI
  gespeichert, `pythonw.exe` gestartet, Bot loggt sich in Discord ein,
  synct 15 Slash-Command-Gruppen, Heartbeat-Loop startet, Channel
  `<pcname>-<user>` wird automatisch erstellt, Erfolgsmeldung
  gepostet.
- Scheduled Task "MoonStreamBot" wird mit korrektem BAT-Pfad als
  Startziel registriert. Status nach Install: "Bereit" (triggert
  beim naechsten Login).

## [1.5.4] - 2026-12-26

### Behoben
- **`bot/moonlight_client.list_paired_hosts()` las falschen Pfad.**
  Moonlight-Qt v5+ speichert `hosts.xml` in `%LOCALAPPDATA%\Moonlight
  Game Streaming Project\Moonlight\`, nicht in `%APPDATA%` (Roaming).
  Die Funktion probiert jetzt alle drei realistischen Orte
  durch (Local, Roaming, portable install dir) und nimmt den ersten
  der existiert.
- **`bot/moonlight_client.pair()` konnte die PIN nie bekommen.**
  Moonlight-Qt v6.2 zeigt die 4-stellige PIN nur in der GUI-Dialogbox,
  nicht in stdout/stderr. Das alte Scrapen von `\d{4}` aus stdout lief
  immer in den Timeout. Neue Umsetzung: Moonlight-Fenster wird mit
  `pair <host>` gestartet (zeigt PIN in GUI auf diesem PC), und der
  Discord-Command liefert sofort die Anleitung zurueck: "Trage die
  PIN aus dem Fenster bei `https://<host>:47990` -> Reiter PIN ein".

### Hinzugefuegt
- **`paths.runtime_root()` respektiert jetzt `MSB_RUNTIME_ROOT`
  Umgebungsvariable.** Nuetzlich fuer Tests (Config-Isolation),
  und die BAT setzt sie bei Preset-Mode fuer saubere Abtrennung.
- End-to-end-Test auf dem Entwicklungsrechner bestanden:
  - 25/25 bot-Module importieren sauber
  - DPAPI Token-Roundtrip (Token ist auf Platte nur verschluesselt
    als base64-Blob, nirgends im Klartext)
  - Bot loggt sich mit echtem Token in Discord ein, synchronisiert
    **15 Slash-Command-Gruppen** zum Server, startet den
    Heartbeat-Loop, Gateway stabil.
  - Tailscale + Moonlight werden am realen Pfad erkannt
    (`C:\Program Files\...`).
  - sysinfo liest CPU/RAM/Disk/GPU/Netzwerk/aktives Fenster korrekt.

## [1.5.3] - 2026-12-26

### Hinzugefügt
- **Preset-Modus für Null-Dialog-Install:** Die BAT hat jetzt oben
  zwei optionale Variablen `TOKEN=` und `GUILD=`. Wenn der User sie
  ausfüllt, schreibt die BAT vor dem mshta-Relaunch eine Datei
  `%LOCALAPPDATA%\MoonStreamBot\preset.txt` mit zwei Zeilen
  (Token, Guild-ID). Der Installer `install.ps1` liest die Datei
  und überspringt die Pop-up-Dialoge komplett. Danach löscht er
  `preset.txt`, damit der Token nicht permanent im Klartext liegt
  (der echte Token wird dann DPAPI-verschlüsselt in bot_konfig.json
  gespeichert, wie bisher).
- Resultat: wer sich lokal eine BAT mit Token drin baut, kann sie
  auf jeden Ziel-PC schicken — Doppelklick → null Fragen → Bot
  installiert sich still, meldet sich via Discord-Channel.

## [1.5.2] - 2026-12-26

### Geändert
- **MoonStreamBot.bat auf 4 Zeilen geschrumpft** (vorher ~240 Zeilen).
  Die gesamte Installationslogik ist in eine `install.ps1` im Repo
  gewandert. Die BAT macht nur noch zwei Dinge:
  1. Fast-Path: wenn Python + Konfig existieren, starte
     `pythonw.exe -m bot` unsichtbar und beende dich.
  2. Sonst: via `mshta.exe` versteckt eine PowerShell starten, die
     `install.ps1` direkt aus dem GitHub-main-Branch zieht und
     ausführt (`iwr | iex`). Base64-`-EncodedCommand` umgeht das
     Quoting-Chaos beim mshta→cmd→powershell Pipeline.
  Der Vorteil: die BAT bleibt ein einziger Mini-Launcher, alle
  Installations- und Setup-Änderungen landen über GitHub direkt
  bei jedem User ohne BAT-Neuverteilung.

### Hinzugefügt
- **`install.ps1`**: GUI-Dialoge (Token, Server-ID), Python-Embed-
  Download, pip-Install, Autostart-Task, Bot-Start, Toast-
  Notifications - alles aus der alten BAT, jetzt in sauberer
  PowerShell.
- Workflow `.github/workflows/build-and-release.yml` lädt
  `install.ps1` zusätzlich zur BAT ins GitHub-Release hoch.

## [1.5.1] - 2026-12-26

### Geändert
- **Erstinstallation ist jetzt KOMPLETT unsichtbar:** Die BAT
  relauncht sich beim allerersten Start via `mshta.exe` im Hidden-Modus
  (Window-Style 0). Downloads, Python-Setup und `pip install` laufen
  ohne jedes sichtbare CMD-Fenster. Nach ~100 ms Fast-Path-Flash
  erscheinen nur noch zwei GUI-Dialoge (Token, Server-ID) und zwei
  Toast-Benachrichtigungen ("Installation läuft..." / "Installation
  fertig").
- Token-/Server-ID-Eingabe per Windows-Forms-InputBox statt
  Konsolen-Prompt (kein `input()` mehr beim Erstinstall).

### Hinzugefügt
- **`bot/first_run.py`**: Beim ersten erfolgreichen `on_ready` legt
  der Bot automatisch einen neuen Discord-Text-Channel an, benannt
  nach Schema `<pcname>-<windows-user>` (bereinigt für Discord-Regex),
  und postet dort "✅ MoonStreamBot v1.5.1 ist online — Installation
  erfolgreich, alles läuft". Wird per Flag-Datei
  `first_run_done.flag` nur einmalig pro Installation ausgelöst.
- Scheduled-Task-Autostart richtet sich beim unsichtbaren Erstinstall
  automatisch auf die BAT-Datei ein (`autostart.enable(bat_path)`) —
  der Bot startet jetzt auch nach Reboot ohne Doppelklick.

## [1.5.0] - 2026-12-24

### Hinzugefügt
- **`MoonStreamBot.bat` – All-in-One Launcher ohne EXE-Build:**
  - Doppelklick auf die BAT installiert beim ersten Start eigenes
    Python-Embedded + alle Dependencies + Bot-Code aus GitHub in den
    versteckten Ordner `%LOCALAPPDATA%\MoonStreamBot\` – **neben der BAT
    entsteht KEIN Ordner**. Die BAT bleibt eine einzelne Datei, lässt
    sich verschieben/umbenennen/kopieren.
  - Weitere Starts laufen über `pythonw.exe` → **komplett unsichtbar,
    kein Konsolenfenster**. Die BAT selbst blitzt beim Doppelklick nur
    ~0.1 s auf (Fast-Path: ist Runtime+Config vorhanden, startet sie
    sofort `pythonw.exe /B` und beendet sich).
  - Konsolen-Modi: `MoonStreamBot.bat --setup/--info/--reset/--update/
    --console/--uninstall/--help`.
  - Update per `MoonStreamBot.bat --update` zieht den Code von GitHub
    frisch, Konfig bleibt erhalten.
  - Die BAT wird als Release-Asset neben der EXE mitgeliefert.
- **Windows-Toast beim Start**: beim ersten `on_ready` erscheint eine
  Benachrichtigung "MoonStreamBot vX.Y online as <machine>", damit man einmal
  sieht dass der Bot wirklich läuft (relevant beim unsichtbaren BAT-Start).
- **`/bot autostart on|off|status`**: legt eine Scheduled Task mit
  `<Hidden>true</Hidden>` + LogonTrigger an (kein Admin nötig). Beim Windows-
  Login startet der Bot wirklich **ohne jedes Aufblitzen eines Fensters**
  (Run-Registry-Keys zeigen ein Fenster kurz an, Scheduled Tasks mit
  Hidden=true nicht).
- **Moonlight-Client im Bot (dieser PC steuert andere PCs wie AnyDesk):**
  - `/moonlight setup` – lädt Moonlight-Qt Portable von GitHub und installiert
    es nach `%LOCALAPPDATA%/MoonlightPortable`.
  - `/moonlight pair host:<name>` – startet Pairing mit einem Sunshine-Host
    und gibt den 4-stelligen PIN zurück, der auf dem Host einzutragen ist.
  - `/moonlight hosts` – listet bereits gepairte Hosts (liest Moonlights
    `hosts.xml`).
  - `/moonlight connect host:<name> app:Desktop` – öffnet Moonlight auf
    diesem PC im Streaming-Modus zum gewählten Host.
  - `/moonlight disconnect` – schließt laufende Moonlight-Fenster.
- **Tailscale-Helper** (für PCs in verschiedenen Netzen):
  - `/tailscale setup` – lädt den Tailscale-MSI-Installer nach
    `%USERPROFILE%/Downloads` (der User installiert selbst, braucht Admin).
  - `/tailscale status` – zeigt Login-Status und Peer-Zahl.
  - `/tailscale ip` – zeigt die eigene 100.x-IP.
  - `/tailscale peers` – listet alle anderen Geräte im Tailnet mit
    Online-Status und IP.

### Realistischer Nutzungsflow
1. Auf Host-PC: EXE starten, `/moonlight start` → Sunshine läuft.
2. Beide PCs: Tailscale installieren und gleichen Account verwenden.
3. Auf Steuer-PC: `/moonlight setup`, dann `/moonlight pair host:<tailscale-ip>`,
   PIN ablesen und auf Host-Sunshine (Browser) eingeben.
4. Danach jederzeit: `/moonlight connect host:<name>` – Moonlight öffnet
   sich Vollbild, du steuerst den anderen PC.

## [1.4.0] - 2026-12-23

### Breaking
- **Alle Discord-Commands sind jetzt auf Englisch** und vereinfacht.
  Mapping der Haupt-Gruppen:
  - `/standort` → `/where`
  - `/ueberwachung` → `/monitor` (`panel`, `stop`, `alerts_set`,
    `alerts_off`, `alerts`)
  - `/prozess` → `/proc` (`top`, `find`, `kill`, `run`)
  - `/dienst` → `/service` (`status`, `start`, `stop`, `list`)
  - `/datei` → `/file` (`list`, `get`, `size`)
  - `/aufnehmen` → `/rec` (`mic`, `mics`, `cam`, `gif`, `png`, `screens`)
  - `/hilfe` → `/help`
  - `/moonlight` Subcommands: `start`, `stop`, `status`, `host`, `client`
  - `/stream remote on|off` (statt `fernsteuerung an|aus`)
  - `/pc` Subcommands komplett englisch (`shot`, `shutdown`, `reboot`,
    `cancel`, `lock`, `clip_read`, `clip_write`, `notify`, `say`,
    `type`, `hotkey`, `click`, `scroll`, `vol`, `mute`, `wallpaper`,
    `screen_off`, `screen_on`, `upload`)
  - `/update`: `check`, `now`, `auto`, `channel`, `repo`
  - `/apps`: `min_all`, `restore`, `close_title`, `close_pid`,
    `close_all`, `uninstall`
  - `/bot`: `restart`, `log`, `machine`, `bind`, `heartbeat`,
    `status_channel`, `peers`
- Alle sichtbaren Antworten/Fehlermeldungen in Discord sind
  englisch und knapper.

### Behoben
- **Auto-Update Respawn-Bug**: Nach Update fehlte das erneute Starten
  der EXE (v1.2.1 Bot blieb offline). `updater.py` nutzt jetzt
  PowerShell `Start-Process` statt eines cmd-Scripts und wartet
  bis zu 15 s auf das Entsperren der alten EXE.

## [1.3.0] - 2026-12-23

### Hinzugefügt
- **Multi-PC-Management** (kompatibel zu HomeCtrl DashboardBot):
  - Jede Bot-Instanz hat einen `machine_name` (Default = Hostname).
  - Alle 30 s Heartbeat-Puls in `#homectrl-status`:
    `[hb] MoonStream@<machine> ts=<unix>`
  - Neue Commands: `/bot machine`, `/bot kanal_binden`,
    `/bot status_kanal`, `/bot heartbeat`, `/bot peers`.
  - Mit `/bot kanal_binden` reagiert jede PC-Instanz nur noch in
    ihrem eigenen Kanal — mehrere PCs können nebeneinander laufen.
  - `/bot peers` zeigt die Online/Idle/Offline-Liste aller
    Heartbeat-Sender im Status-Kanal.

## [1.2.1] - 2026-12-23

### Behoben
- `/dienst liste` scheiterte bei Dienstnamen mit Umlauten
  (PowerShell-Output war nicht UTF-8). PS-Ausgabe wird jetzt
  explizit als UTF-8 gelesen.

## [1.2.0] - 2026-12-23

### Hinzugefügt
- Aufnahmen: Mikrofon (WAV), Webcam (JPG), Screen-Recording als GIF,
  Einzel-Screenshot pro Monitor
- Fernsteuerung: `tippen`, `tastenkombi`, Maus-Klick/Scroll,
  Lautstärke, Stumm, Wallpaper, Monitor an/aus
- Datei-Upload (Discord → PC)
- `/apps` Gruppe: alle minimieren, Fenster per Titel/PID schließen,
  alle sichtbaren schließen, Programme per `winget` deinstallieren
- `/system wlan_passwoerter`, `installierte_programme`,
  `verbindungen`, `cpu_pro_kern`
- `/bot` Gruppe: version, neustart, log
- Logging in `MoonStreamBot-Daten/bot.log`

### Abhängigkeiten
- `sounddevice`, `soundfile`, `opencv-python-headless`, `mss`,
  `pycaw`, `comtypes`

## [1.1.0] - 2026-12-23

### Hinzugefügt
- Live-Panel (`/ueberwachung panel`), Alarmschwellen
- Erweiterte System-Infos: GPU, Temperaturen, Akku, USB, Fenster
- `/prozess` Gruppe, `/dienst` Gruppe, `/datei` Gruppe
- Clipboard, Toast, TTS
- **Auto-Update via GitHub Releases** (`/update …`)

## [1.0.0] - 2026-12-23

### Erste Version
- Browser-Stream (Cloudflare) über `/stream …`
- Moonlight / Sunshine über `/moonlight …`
- PC-Standort über `/standort`
- Grundlegende PC-Steuerung
- Token mit Windows DPAPI verschlüsselt
