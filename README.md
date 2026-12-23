# MoonStreamBot

Ein Discord-Bot für Windows, der drei Werkzeuge in einer einzigen EXE bündelt
(Cloudflare-Browser-Stream, Moonlight/Sunshine-Gaming-Stream, PC-Ortung) und
deinen PC über Discord fernsteuert und überwacht.

> **Wichtig:** Betreibe den Bot nur auf deinem eigenen PC. Viele Commands
> (Keyboard-Simulation, Fenster schließen, WLAN-Passwörter, Mikrofon-Aufnahme,
> Screenshots) sind mächtig und sollten nie auf fremden Rechnern laufen.

---

## Features

- **Browser-Stream** (Cloudflare Quick Tunnel) mit Discord-Link und Stopp-Button
- **Moonlight / Sunshine**-Host starten/stoppen, Setup-ZIPs im Chat verteilen
- **PC-Standort** via WLAN-Scan (Apple, beaconDB, Windows, optional Google)
- **Live-Panel** (CPU/RAM/Disk/GPU/Netz, aktualisiert sich automatisch)
- **Schwellwert-Alarme** (Discord-Ping bei hoher Auslastung)
- **Aufnahmen**: Mikrofon (WAV), Webcam (JPG), Screen (PNG und animiertes GIF)
- **Fernsteuerung**: Keyboard, Maus, Lautstärke, Wallpaper, Monitor an/aus
- **Prozesse & Dienste**: Top-Liste, suchen, beenden, Services starten/stoppen
- **Fenster / Apps**: minimieren, einzeln oder alle sichtbaren schließen,
  Programme per `winget` deinstallieren
- **System-Infos**: GPU, Temperaturen, Akku, USB-Geräte, Netzwerk-Verbindungen,
  installierte Programme, gespeicherte **WLAN-Passwörter**, pro-Kern-Auslastung
- **Dateien**: Ordner listen, Datei vom PC holen, Datei aus Discord auf den PC
- **Allgemein**: Shutdown/Reboot/Lock, Clipboard-Lesen/Schreiben,
  Windows-Toasts, TTS, Bot-Selbstneustart, Log-Abruf
- **Auto-Update** aus GitHub Releases (prüft alle 60 min, tauscht EXE und
  startet den Bot neu)

---

## Sicherheit

- **Discord-Token** wird mit **Windows DPAPI** (`CryptProtectData`)
  verschlüsselt neben der EXE gespeichert. Nur dein Windows-Benutzer auf
  diesem PC kann ihn entschlüsseln.
- Sensible Commands verlangen im Discord-Server die Rolle *Administrator*
  oder *Server verwalten*.
- Commands wirken nur im eingetragenen Server; Direktnachrichten / andere
  Server werden ignoriert.
- Der Bot committet nichts automatisch zurück und öffnet keine Ports — alles
  läuft ausgehend über die Discord-Gateway.

---

## Installation (Endnutzer)

1. Neueste `MoonStreamBot.exe` aus [Releases](../../releases) laden, in einen
   Ordner legen (z.B. `Desktop\MoonStreamBot\`).
2. `MoonStreamBot.exe --setup` ausführen und eintragen:
   - Discord-Bot-Token
   - Server-ID
   - optional: Kanal-ID
   - `owner/name` dieses Repos für Auto-Update
3. `MoonStreamBot.exe` starten, im Discord `/hilfe` für die Command-Liste.

---

## Entwicklung

### Lokaler Build

```powershell
git clone https://github.com/sayamuhbani59-collab/MoonStreamBot.git
cd REPO
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
.\scripts\prepare.ps1           # lädt cloudflared.exe in resources/
pyinstaller --clean --noconfirm MoonStreamBot.spec
# -> dist\MoonStreamBot.exe
```

### Release veröffentlichen

1. Version in [`bot/__init__.py`](bot/__init__.py) erhöhen
2. [`CHANGELOG.md`](CHANGELOG.md) ergänzen
3. Commit + Tag:
   ```powershell
   git commit -am "Release v1.3.0"
   git tag v1.3.0
   git push origin main --tags
   ```
4. GitHub Actions baut die EXE auf einem Windows-Runner und erstellt ein
   Release mit `MoonStreamBot.exe` als Asset.
5. Laufende Bots mit korrekt eingetragenem Repo aktualisieren sich innerhalb
   60 Minuten selbst (oder sofort via `/update jetzt`).

Der Workflow heißt [build-and-release.yml](.github/workflows/build-and-release.yml)
und läuft bei jedem Tag-Push `v*.*.*` sowie manuell.

---

## Projekt-Struktur

```
bot/                    Python-Quellen (Discord-Bot, Module pro Thema)
resources/              mitgepackte Binaries + Skripte
    stream_cloudflare/  PS1-Skripte, StreamServer.cs, Template-Config
    moonlight/          Host- und Steuer-PC-Setup-ZIPs
    ort/                PcStandort.exe (WLAN-Ortung)
launcher.py             PyInstaller-Entry-Point
MoonStreamBot.spec      Build-Konfiguration
scripts/                Hilfs-Skripte (prepare.ps1 lädt cloudflared)
.github/workflows/      GitHub-Actions-Build-Workflow
```

---

## Lizenz

[MIT](LICENSE)
