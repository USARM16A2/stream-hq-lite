@echo off
rem Rebuilds the game mod's DLL on Windows, with the compiler that comes with Windows. Needed after changing a .cs file,
rem and sometimes after a big game update. It only writes StreamHQ_SevenDaysPlus\StreamHQ.SevenDaysPlus.dll next to this
rem folder; run "Install the game mod" afterwards.
rem If the game is somewhere else:  set "GAME=D:\...\7 Days To Die"  first.
setlocal
if "%GAME%"=="" set "GAME=C:\Program Files (x86)\Steam\steamapps\common\7 Days To Die"
set "M=%GAME%\7DaysToDie_Data\Managed"
set "HARMONY=%GAME%\Mods\0_TFP_Harmony\0Harmony.dll"
set "CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%M%\Assembly-CSharp.dll" ( echo The game isn't in "%GAME%". Set GAME first, see the top of this file. & exit /b 2 )
if not exist "%HARMONY%" ( echo Missing: "%HARMONY%". Verify the game's files in Steam. & exit /b 2 )
"%CSC%" /nologo /noconfig /nostdlib+ /target:library /optimize+ /warn:4 /out:"%~dp0..\StreamHQ_SevenDaysPlus\StreamHQ.SevenDaysPlus.dll" ^
  /r:"%M%\mscorlib.dll" /r:"%M%\System.dll" /r:"%M%\System.Core.dll" /r:"%M%\netstandard.dll" /r:"%M%\MemoryPack.dll" ^
  /r:"%M%\Assembly-CSharp.dll" /r:"%M%\UnityEngine.CoreModule.dll" /r:"%M%\UnityEngine.IMGUIModule.dll" ^
  /r:"%M%\UnityEngine.TextRenderingModule.dll" /r:"%HARMONY%" "%~dp0*.cs"
if errorlevel 1 ( echo BUILD FAILED & exit /b 1 )
echo Built.
