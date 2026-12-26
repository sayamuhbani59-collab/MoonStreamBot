@echo off
rem ========================================================================
rem  MoonStreamBot - All-in-One Launcher Batch  (v1.5.1)
rem
rem  DOPPELKLICK-VERHALTEN:
rem    * Bereits installiert UND konfiguriert
rem      -> Bot startet UNSICHTBAR (pythonw.exe, kein Fenster)
rem    * Erster Start / noch keine Konfig
rem      -> relaunch via mshta.exe (komplett unsichtbar)
rem      -> GUI-Dialog fuer Token + Server-ID
rem      -> stiller Download + Install (kein CMD-Fenster)
rem      -> Toast "Installation laeuft..."  und  "Installation fertig"
rem      -> Bot verbindet sich, legt Channel <pcname>-<user> an
rem         und postet dort "Installation erfolgreich, alles laeuft"
rem
rem  SICHTBARE MODI (ueber Kommandozeile):
rem    MoonStreamBot.bat --setup      Token/Server/Repo neu
rem    MoonStreamBot.bat --info       Zeigt Konfig
rem    MoonStreamBot.bat --reset      Loescht Konfig
rem    MoonStreamBot.bat --update     Code von GitHub holen
rem    MoonStreamBot.bat --console    Startet sichtbar (Debug)
rem    MoonStreamBot.bat --uninstall  Loescht Runtime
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
set "INSTALL_LOCK=%RUNTIME%\install.lock"
set "INSTALL_LOG=%RUNTIME%\install.log"

rem --- Mode-Erkennung ---
if "%~1"=="__hidden_install__" goto hidden_install

rem --- Explizite Kommandozeilenmodi (sichtbar) ---
if not "%~1"=="" goto parse_args

rem --- FAST PATH: wenn fertig eingerichtet, sofort unsichtbar starten ---
if exist "%PYW%" if exist "%CONFIG%" (
    pushd "%BOT_DIR%"
    start "" /B "%PYW%" -m bot
    popd
    exit /b 0
)

rem --- Erstinstallation noch noetig: komplett unsichtbar relaunchen ---
rem mshta startet uns mit Fenster-Modus 0 (hidden) neu, wir sterben sofort.
start "" mshta.exe "javascript:new ActiveXObject('WScript.Shell').Run('\""%~f0\"" __hidden_install__',0,false);close();"
exit /b 0


rem ========================================================================
rem  HIDDEN INSTALL  (laeuft unsichtbar via mshta-relaunch)
rem ========================================================================
:hidden_install
rem Mutex: nicht zweimal parallel installieren
if exist "%INSTALL_LOCK%" exit /b 0
mkdir "%RUNTIME%" 2>nul
>  "%INSTALL_LOCK%" echo %DATE% %TIME%

rem --- Schritt 1: Token + Server-ID per GUI-Dialog abfragen (VOR Install) ---
set "TOKEN="
set "GUILD="

for /f "usebackq delims=" %%T in (`powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "[void][System.Reflection.Assembly]::LoadWithPartialName('Microsoft.VisualBasic'); $r = [Microsoft.VisualBasic.Interaction]::InputBox('Discord-Bot-Token eingeben:' + [char]10 + '(wird mit DPAPI verschluesselt gespeichert, nur dieser Windows-User kann ihn entschluesseln)','MoonStreamBot Setup',''); if ([string]::IsNullOrWhiteSpace($r)) { 'CANCEL' } else { $r.Trim() }"`) do set "TOKEN=%%T"

if "%TOKEN%"=="CANCEL" goto hidden_cancel
if "%TOKEN%"=="" goto hidden_cancel

for /f "usebackq delims=" %%G in (`powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "[void][System.Reflection.Assembly]::LoadWithPartialName('Microsoft.VisualBasic'); $r = [Microsoft.VisualBasic.Interaction]::InputBox('Discord-Server-ID eingeben:' + [char]10 + '(Rechtsklick auf deinen Server -> Server-ID kopieren)','MoonStreamBot Setup',''); if ($r -notmatch '^\d+$') { 'CANCEL' } else { $r.Trim() }"`) do set "GUILD=%%G"

if "%GUILD%"=="CANCEL" goto hidden_cancel
if "%GUILD%"=="" goto hidden_cancel

rem --- Schritt 2: Toast "Installation laeuft..." ---
start "" /B powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; $n = New-Object System.Windows.Forms.NotifyIcon; $n.Icon = [System.Drawing.SystemIcons]::Information; $n.Visible = $true; $n.ShowBalloonTip(6000, 'MoonStreamBot', 'Installation laeuft im Hintergrund (ca. 2-3 Minuten). Du wirst benachrichtigt wenn der Bot bereit ist.', [System.Windows.Forms.ToolTipIcon]::Info); Start-Sleep -Seconds 7; $n.Dispose()"

rem --- Schritt 3: Python Embed (~10 MB) ---
>> "%INSTALL_LOG%" echo [1/4] Download Python %PY_VERSION%
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/%PY_VERSION%/python-%PY_VERSION%-embed-amd64.zip' -OutFile '%RUNTIME%\py.zip'" >> "%INSTALL_LOG%" 2>&1
if errorlevel 1 goto hidden_fail
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "Expand-Archive -Force '%RUNTIME%\py.zip' '%PY_DIR%'" >> "%INSTALL_LOG%" 2>&1
if errorlevel 1 goto hidden_fail
del /q "%RUNTIME%\py.zip" 2>nul

rem Python-Embedded braucht einen Patch, damit `import site` + pip laufen
for %%F in ("%PY_DIR%\python*._pth") do (
  >> "%%~F" echo import site
)

rem --- Schritt 4: pip ---
>> "%INSTALL_LOG%" echo [2/4] pip
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri 'https://bootstrap.pypa.io/get-pip.py' -OutFile '%PY_DIR%\get-pip.py'" >> "%INSTALL_LOG%" 2>&1
if errorlevel 1 goto hidden_fail
"%PY%" "%PY_DIR%\get-pip.py" --no-warn-script-location >> "%INSTALL_LOG%" 2>&1
if errorlevel 1 goto hidden_fail

rem --- Schritt 5: Bot-Code von GitHub ---
>> "%INSTALL_LOG%" echo [3/4] Bot-Code (%REPO_OWNER%/%REPO_NAME%, %REPO_BRANCH%)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri 'https://github.com/%REPO_OWNER%/%REPO_NAME%/archive/refs/heads/%REPO_BRANCH%.zip' -OutFile '%RUNTIME%\src.zip'" >> "%INSTALL_LOG%" 2>&1
if errorlevel 1 goto hidden_fail
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "Expand-Archive -Force '%RUNTIME%\src.zip' '%RUNTIME%\_src'" >> "%INSTALL_LOG%" 2>&1
if errorlevel 1 goto hidden_fail
if exist "%BOT_DIR%" rmdir /s /q "%BOT_DIR%"
move "%RUNTIME%\_src\%REPO_NAME%-%REPO_BRANCH%" "%BOT_DIR%" >nul
rmdir /s /q "%RUNTIME%\_src" 2>nul
del /q "%RUNTIME%\src.zip" 2>nul

rem --- Schritt 6: Dependencies (das dauert ~90 Sekunden) ---
>> "%INSTALL_LOG%" echo [4/4] Dependencies installieren
"%PY%" -m pip install --no-warn-script-location -r "%BOT_DIR%\requirements.txt" >> "%INSTALL_LOG%" 2>&1
if errorlevel 1 goto hidden_fail

rem --- Schritt 7: Konfig schreiben (Token verschluesselt via Bot-Config) ---
set "MSB_TOKEN=%TOKEN%"
set "MSB_GUILD=%GUILD%"
set "MSB_REPO=%REPO_OWNER%/%REPO_NAME%"
set "MSB_SRC=%BOT_DIR%"

pushd "%BOT_DIR%"
"%PY%" -c "import os,sys; sys.path.insert(0, os.environ['MSB_SRC']); from bot import config; config.set_token(os.environ['MSB_TOKEN']); config.set_guild_id(int(os.environ['MSB_GUILD'])); config.set_update_repo(os.environ['MSB_REPO'])" >> "%INSTALL_LOG%" 2>&1
set "SAVE_EXIT=%errorlevel%"
popd

set "MSB_TOKEN="
set "MSB_GUILD="
set "MSB_REPO="
set "MSB_SRC="

if not "%SAVE_EXIT%"=="0" goto hidden_fail

rem --- Schritt 8: Bot unsichtbar starten ---
pushd "%BOT_DIR%"
start "" /B "%PYW%" -m bot
popd

rem --- Schritt 9: Autostart via Scheduled Task (hidden) einrichten ---
pushd "%BOT_DIR%"
"%PY%" -c "import os,sys; sys.path.insert(0, r'%BOT_DIR%'); from bot import autostart; autostart.enable(r'%~f0')" >> "%INSTALL_LOG%" 2>&1
popd

rem --- Lock entfernen + Erfolgs-Toast ---
del /q "%INSTALL_LOCK%" 2>nul

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; $n = New-Object System.Windows.Forms.NotifyIcon; $n.Icon = [System.Drawing.SystemIcons]::Information; $n.Visible = $true; $n.ShowBalloonTip(10000, 'MoonStreamBot', 'Installation fertig! Der Bot laeuft im Hintergrund und meldet sich gleich in Discord (Channel: <pcname>-<user>).', [System.Windows.Forms.ToolTipIcon]::Info); Start-Sleep -Seconds 11; $n.Dispose()"

exit /b 0

:hidden_cancel
del /q "%INSTALL_LOCK%" 2>nul
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "Add-Type -AssemblyName PresentationFramework; [System.Windows.MessageBox]::Show('Setup abgebrochen - keine Aenderungen vorgenommen. Doppelklicke die BAT erneut um es zu wiederholen.','MoonStreamBot Setup','OK','Information')" >nul 2>&1
exit /b 1

:hidden_fail
del /q "%INSTALL_LOCK%" 2>nul
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "Add-Type -AssemblyName PresentationFramework; [System.Windows.MessageBox]::Show('Installation fehlgeschlagen. Details:' + [char]10 + '%INSTALL_LOG%' + [char]10 + [char]10 + 'Pruefe deine Internetverbindung und deaktiviere ggf. kurz den Antivirus (PowerShell-Downloads werden manchmal geblockt). Dann doppelklicke erneut.','MoonStreamBot','OK','Error')" >nul 2>&1
exit /b 1


rem ========================================================================
rem  Sichtbare Kommandozeilenmodi
rem ========================================================================
:parse_args
setlocal enabledelayedexpansion
title MoonStreamBot

set "ACTION=%~1"
if /I "%ACTION%"=="--uninstall" goto uninstall
if /I "%ACTION%"=="--help"      goto show_help
if /I "%ACTION%"=="/?"          goto show_help

rem Alle anderen Modi brauchen eine fertige Installation
if not exist "%PY%" (
    echo.
    echo MoonStreamBot ist noch nicht installiert. Bitte zuerst per Doppelklick
    echo starten - die Installation laeuft dann unsichtbar im Hintergrund.
    pause
    exit /b 1
)

if /I "%ACTION%"=="--setup"     goto run_setup
if /I "%ACTION%"=="--info"      goto run_info
if /I "%ACTION%"=="--reset"     goto run_reset
if /I "%ACTION%"=="--update"    goto run_update
if /I "%ACTION%"=="--console"   goto run_console
goto show_help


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
taskkill /F /IM pythonw.exe /FI "WINDOWTITLE eq MoonStreamBot*" >nul 2>&1

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri 'https://github.com/%REPO_OWNER%/%REPO_NAME%/archive/refs/heads/%REPO_BRANCH%.zip' -OutFile '%RUNTIME%\src.zip'" || goto update_fail
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "Expand-Archive -Force '%RUNTIME%\src.zip' '%RUNTIME%\_src'" || goto update_fail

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

echo [Update] Dependencies aktualisieren ...
"%PY%" -m pip install --upgrade --no-warn-script-location -r "%BOT_DIR%\requirements.txt"

echo [Update] Fertig. Starte Bot neu.
pushd "%BOT_DIR%"
start "" /B "%PYW%" -m bot
popd
exit /b 0

:update_fail
echo.
echo FEHLER beim Update. Pruefe deine Internetverbindung.
pause
exit /b 1


:uninstall
echo.
echo ==========================================================================
echo   MoonStreamBot deinstallieren
echo ==========================================================================
echo.
echo   Dies loescht:
echo     %RUNTIME%
echo     + Scheduled Task "MoonStreamBot" (Autostart)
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
echo MoonStreamBot Launcher v1.5.1
echo.
echo Nutzung:
echo   MoonStreamBot.bat              Startet den Bot unsichtbar (Standard)
echo   MoonStreamBot.bat --console    Startet im sichtbaren Fenster (Debug)
echo   MoonStreamBot.bat --setup      Token/Server/Repo neu eintragen
echo   MoonStreamBot.bat --info       Zeigt aktuelle Konfig
echo   MoonStreamBot.bat --reset      Loescht die Konfig
echo   MoonStreamBot.bat --update     Holt neuesten Code aus GitHub
echo   MoonStreamBot.bat --uninstall  Loescht die lokale Runtime
echo.
pause
exit /b 0
