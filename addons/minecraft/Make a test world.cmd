@echo off
rem Makes a new, private Minecraft world for trying the add-on. It never touches your own worlds or servers.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0test-world.ps1"
pause
