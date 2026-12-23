@echo off
rem Notloesung, falls .vbs-Dateien auf diesem PC blockiert sind.
start "" powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0stop.ps1"
