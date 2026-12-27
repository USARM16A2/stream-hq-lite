@echo off
set "HQ=%~dp0"
powershell -NoProfile -Command "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut($d+'\Stream HQ Lite.lnk'); $s.TargetPath=$env:HQ+'runtime\pythonw.exe'; $s.Arguments='-I -B \"'+$env:HQ+'app\launch.py\"'; $s.WorkingDirectory=$env:HQ; $s.IconLocation=$env:HQ+'app\icon.ico'; $s.Save()"
if errorlevel 1 (echo The shortcut could not be made.) else (echo Done. Stream HQ Lite is on your desktop.)
pause
