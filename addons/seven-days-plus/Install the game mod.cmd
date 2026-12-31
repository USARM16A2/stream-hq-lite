@echo off
rem Copies the game mod into 7 Days to Die. Run it again after updating the add-on.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
pause
