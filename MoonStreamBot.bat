@echo off
rem ========================================================================
rem  MoonStreamBot - All-in-One Launcher Batch
rem
rem  Doppelklick-Verhalten:
rem    * Bereits installiert UND konfiguriert → startet UNSICHTBAR
rem      (BAT-Fenster blitzt nur ~0.1 s auf, kein Konsolenfenster
rem       waehrend der Bot laeuft - pythonw.exe im Hintergrund)
rem    * Erster Start → zeigt sichtbares Fenster fuer Setup/Downloads
rem
rem  Konsolen-Modi:
rem    MoonStreamBot.bat --setup    - Token/Server/Repo eintragen
rem    MoonStreamBot.bat --info     - Zeigt was eingerichtet ist
rem    MoonStreamBot.bat --reset    - Loescht die Konfig
rem    MoonStreamBot.bat --update   - Aktualisiert Bot-Code von GitHub
rem    MoonStreamBot.bat --console  - Startet sichtbar (zum Debuggen)
rem    MoonStreamBot.bat --uninstall - Loescht die lokale Runtime
rem ========================================================================

rem --- Konfiguration ---
set "REPO_OWNER=sayamuhbani59-collab"
set "REPO_NAME=MoonStreamBot"
set "REPO_BRANCH=main"
set "PY_VERSION=3.12.7"

rem --- Pfade: BAT bleibt allein, alles landet versteckt in AppData ---
set "RUNTIME=%LOCALAPPDATA%\MoonStreamBot"
set "PY_DIR=%RUNTIME%\python"
set "BOT_DIR=%RUNTIME%\src"
set "PY=%PY_DIR%\python.exe"
set "PYW=%PY_DIR%\pythonw.exe"
set "CONFIG=%BOT_DIR%\MoonStreamBot-Daten\bot_konfig.json"

rem --- FAST PATH: wenn bereit, sofort unsichtbar starten und raus ---
if not "%~1"=="" goto parse_args
if not exist "%PYW%"    goto parse_args
if not exist "%CONFIG%" goto parse_args
pushd "%BOT_DIR%"
start "" /B "%PYW%" -m bot
popd
exit /b 0

:parse_args
setlocal enabledelayedexpansion
title MoonStreamBot

set "ACTION=%~1"
if /I "%ACTION%"=="--uninstall" goto uninstall
if not exist "%PY%" goto first_install
if not exist "%BOT_DIR%\bot\__init__.py" goto first_install

if /I "%ACTION%"=="--setup"     goto run_setup
if /I "%ACTION%"=="--info"      goto run_info
if /I "%ACTION%"=="--reset"     goto run_reset
if /I "%ACTION%"=="--update"    goto run_update
if /I "%ACTION%"=="--console"   goto run_console
if /I "%ACTION%"=="--help"      goto show_help
if /I "%ACTION%"=="/?"          goto show_help

rem Installiert aber keine Konfig? -> Setup
if not exist "%CONFIG%" goto run_setup

rem Fallback (sollte nie erreicht werden, Fast-Path greift schon)
goto run_silent


rem ========================================================================
rem  Erstinstallation
rem ========================================================================
:first_install
echo.
echo ==========================================================================
echo   MoonStreamBot - Erstinstallation
echo ==========================================================================
echo.
echo   Dies passiert nur einmal. Dauer: ca. 3-5 Minuten.
echo   Nichts wird neben der BAT angelegt - alles landet versteckt in:
echo     %RUNTIME%
echo.
echo   Diese BAT bleibt eine einzelne Datei. Du kannst sie verschieben,
echo   umbenennen oder kopieren - der Bot findet sich selbst wieder.
echo.

mkdir "%RUNTIME%" 2>nul

echo [1/4] Lade Python %PY_VERSION% (ca 10 MB) ...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/%PY_VERSION%/python-%PY_VERSION%-embed-amd64.zip' -OutFile '%RUNTIME%\py.zip'" || goto download_fail
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "Expand-Archive -Force '%RUNTIME%\py.zip' '%PY_DIR%'" || goto download_fail
del /q "%RUNTIME%\py.zip"

rem Python-Embedded braucht einen Patch, damit `import site` + pip laufen
for %%F in ("%PY_DIR%\python*._pth") do (
  echo import site>> "%%~F"
)

echo [2/4] Lade pip ...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri 'https://bootstrap.pypa.io/get-pip.py' -OutFile '%PY_DIR%\get-pip.py'" || goto download_fail
"%PY%" "%PY_DIR%\get-pip.py" --no-warn-script-location || goto install_fail

echo [3/4] Lade Bot-Code aus GitHub (%REPO_OWNER%/%REPO_NAME%, Branch %REPO_BRANCH%) ...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri 'https://github.com/%REPO_OWNER%/%REPO_NAME%/archive/refs/heads/%REPO_BRANCH%.zip' -OutFile '%RUNTIME%\src.zip'" || goto download_fail
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "Expand-Archive -Force '%RUNTIME%\src.zip' '%RUNTIME%\_src'" || goto download_fail
if exist "%BOT_DIR%" rmdir /s /q "%BOT_DIR%"
move "%RUNTIME%\_src\%REPO_NAME%-%REPO_BRANCH%" "%BOT_DIR%" >nul
rmdir /s /q "%RUNTIME%\_src"
del /q "%RUNTIME%\src.zip"

echo [4/4] Installiere Dependencies (das kann ein paar Minuten dauern) ...
"%PY%" -m pip install --no-warn-script-location -r "%BOT_DIR%\requirements.txt" || goto install_fail

echo.
echo ==========================================================================
echo   Fertig! Konfiguriere jetzt deinen Discord-Token:
echo ==========================================================================
"%PY%" -m bot --setup --src "%BOT_DIR%" 2>nul || (
  pushd "%BOT_DIR%"
  "%PY%" -m bot --setup
  popd
)
echo.
echo Fertig eingerichtet. Doppelklick auf MoonStreamBot.bat startet den Bot
echo in Zukunft UNSICHTBAR im Hintergrund.
echo.
pause
goto :eof


rem ========================================================================
rem  Fehlerbehandlung
rem ========================================================================
:download_fail
echo.
echo FEHLER beim Download. Pruefe deine Internetverbindung und starte die
echo BAT neu. Oder deaktiviere kurz den Antivirus (PowerShell-Downloads
echo werden manchmal geblockt).
echo.
pause
exit /b 1

:install_fail
echo.
echo FEHLER beim Installieren von Python-Paketen. Loesche den Ordner
echo "%RUNTIME%" und starte die BAT neu.
echo.
pause
exit /b 1


rem ========================================================================
rem  Normale Ausfuehrung
rem ========================================================================
:run_silent
pushd "%BOT_DIR%"
start "" "%PYW%" -m bot
popd
exit /b 0

:run_console
pushd "%BOT_DIR%"
"%PY%" -m bot
popd
exit /b %errorlevel%

:run_setup
pushd "%BOT_DIR%"
"%PY%" -m bot --setup
popd
pause
exit /b %errorlevel%

:run_info
pushd "%BOT_DIR%"
"%PY%" -m bot --info
popd
pause
exit /b %errorlevel%

:run_reset
pushd "%BOT_DIR%"
"%PY%" -m bot --reset
popd
pause
exit /b %errorlevel%

:run_update
echo [Update] Lade neueste Version aus GitHub ...
rem Falls der Bot laeuft, beenden
taskkill /F /IM pythonw.exe /FI "WINDOWTITLE eq MoonStreamBot*" >nul 2>&1

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri 'https://github.com/%REPO_OWNER%/%REPO_NAME%/archive/refs/heads/%REPO_BRANCH%.zip' -OutFile '%RUNTIME%\src.zip'" || goto download_fail
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "Expand-Archive -Force '%RUNTIME%\src.zip' '%RUNTIME%\_src'" || goto download_fail

rem Konfig (MoonStreamBot-Daten) im alten Verzeichnis sichern
set "BACKUP_CONFIG="
if exist "%BOT_DIR%\MoonStreamBot-Daten" (
  move "%BOT_DIR%\MoonStreamBot-Daten" "%RUNTIME%\_cfg-backup" >nul
  set "BACKUP_CONFIG=1"
)
rmdir /s /q "%BOT_DIR%"
move "%RUNTIME%\_src\%REPO_NAME%-%REPO_BRANCH%" "%BOT_DIR%" >nul
rmdir /s /q "%RUNTIME%\_src"
del /q "%RUNTIME%\src.zip"
if defined BACKUP_CONFIG (
  move "%RUNTIME%\_cfg-backup" "%BOT_DIR%\MoonStreamBot-Daten" >nul
)

echo [Update] Dependencies neu installieren (falls neu) ...
"%PY%" -m pip install --upgrade --no-warn-script-location -r "%BOT_DIR%\requirements.txt"

echo [Update] Fertig. Starte Bot neu.
start "" "%~f0"
exit /b 0

:run_uninstall
:uninstall
echo.
echo ==========================================================================
echo   MoonStreamBot deinstallieren
echo ==========================================================================
echo.
echo   Dies loescht:
echo     %RUNTIME%
echo     + Scheduled Task "MoonStreamBot" (falls Autostart aktiv)
echo.
echo   Die BAT-Datei selbst bleibt bestehen.
echo.
choice /C YN /M "Wirklich loeschen"
if errorlevel 2 goto :eof
taskkill /F /IM pythonw.exe /FI "WINDOWTITLE eq MoonStreamBot*" >nul 2>&1
schtasks /Delete /TN MoonStreamBot /F >nul 2>&1
if exist "%RUNTIME%" rmdir /s /q "%RUNTIME%"
echo Weg.
pause
exit /b 0

:show_help
echo.
echo MoonStreamBot Launcher
echo.
echo Nutzung:
echo   MoonStreamBot.bat              Startet den Bot unsichtbar (Standard)
echo   MoonStreamBot.bat --console    Startet im sichtbaren Fenster
echo   MoonStreamBot.bat --setup      Token/Server/Repo neu eintragen
echo   MoonStreamBot.bat --info       Zeigt aktuelle Konfig
echo   MoonStreamBot.bat --reset      Loescht die Konfig
echo   MoonStreamBot.bat --update     Holt neuesten Code aus GitHub
echo   MoonStreamBot.bat --uninstall  Loescht die lokale Runtime
echo.
pause
exit /b 0
