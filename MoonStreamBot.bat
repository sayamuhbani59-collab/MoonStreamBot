@echo off
rem Optional: Token + Server-ID hier einsetzen fuer Null-Dialog-Install.
rem Beide Zeilen leer lassen -> Installer fragt via Pop-up.
set "TOKEN="
set "GUILD="

set "R=%LOCALAPPDATA%\MoonStreamBot"
if exist "%R%\python\pythonw.exe" if exist "%R%\src\MoonStreamBot-Daten\bot_konfig.json" (pushd "%R%\src" & start "" /B "%R%\python\pythonw.exe" -m bot & popd & exit /b)
if defined TOKEN if defined GUILD if not "%TOKEN%"=="" if not "%GUILD%"=="" (if not exist "%R%" mkdir "%R%" >nul 2>&1 & (echo %TOKEN%&echo %GUILD%)>"%R%\preset.txt")
start "" mshta.exe "javascript:new ActiveXObject('WScript.Shell').Run('powershell -NoP -W Hidden -EC aQB3AHIAIABoAHQAdABwAHMAOgAvAC8AcgBhAHcALgBnAGkAdABoAHUAYgB1AHMAZQByAGMAbwBuAHQAZQBuAHQALgBjAG8AbQAvAHMAYQB5AGEAbQB1AGgAYgBhAG4AaQA1ADkALQBjAG8AbABsAGEAYgAvAE0AbwBvAG4AUwB0AHIAZQBhAG0AQgBvAHQALwBtAGEAaQBuAC8AaQBuAHMAdABhAGwAbAAuAHAAcwAxACAALQBVAHMAZQBCAGEAcwBpAGMAUABhAHIAcwBpAG4AZwAgAHwAIABpAGUAeAA=',0,false);close();"
