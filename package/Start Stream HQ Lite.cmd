@echo off
if not exist "%~dp0runtime\pythonw.exe" goto unpack
start "" "%~dp0runtime\pythonw.exe" -I -B "%~dp0app\launch.py"
exit /b
:unpack
echo Some files are missing. Right-click the zip, choose Extract All, then start it from the new folder.
pause
