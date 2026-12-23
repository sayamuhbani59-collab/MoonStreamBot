# Changelog

Alle wichtigen Änderungen an diesem Projekt. Das Format folgt
[Keep a Changelog](https://keepachangelog.com/) und [SemVer](https://semver.org/).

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
