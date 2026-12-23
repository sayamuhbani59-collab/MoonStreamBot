@echo off
rem Notloesung, falls .vbs-Dateien auf diesem PC blockiert sind (ein Fenster blitzt kurz auf).
start "" powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0server.ps1"
