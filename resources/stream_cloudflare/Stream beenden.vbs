' Beendet den Stream (unsichtbar). Der Discord-Bot setzt die Nachricht auf "Stream beendet".
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
CreateObject("WScript.Shell").Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & dir & "\app\stop.ps1""", 0, True
