' Startet den Stream komplett unsichtbar: kein Fenster, nichts in der Taskleiste.
' Der Link kommt per Discord-Bot, liegt in der Zwischenablage und in "Aktueller Link.txt".
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
CreateObject("WScript.Shell").Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & dir & "\app\server.ps1""", 0, False
