; Installs for the person who runs it, so Windows never asks for an administrator. Built by make_installer.py.
; People's settings are in %LOCALAPPDATA%\Stream HQ Lite. Nothing here writes to that folder or deletes from it.
Unicode true
ManifestDPIAware true
!include MUI2.nsh
!include LogicLib.nsh
!include x64.nsh
!include WinVer.nsh

!define APP "Stream HQ Lite"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\StreamHQLite"
Name "${APP}"
OutFile "${OUT}"
InstallDir "$LOCALAPPDATA\Programs\${APP}"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText "${APP} ${VERSION}"
VIProductVersion "${FOUR}"
VIAddVersionKey "ProductName" "${APP}"
VIAddVersionKey "CompanyName" "Avarice777"
VIAddVersionKey "FileDescription" "${APP} installer"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Avarice777"

!define MUI_ICON "${WORK}\icon.ico"
!define MUI_UNICON "${WORK}\icon.ico"
!define MUI_WELCOMEFINISHPAGE_BITMAP "${WORK}\side.bmp"
!define MUI_UNWELCOMEFINISHPAGE_BITMAP "${WORK}\side.bmp"
!define MUI_WELCOMEPAGE_TITLE "Install ${APP}"
!define MUI_WELCOMEPAGE_TEXT "This puts ${APP} on your computer, in your Start menu and, if you like, on your desktop.$\r$\n$\r$\nAlready using it from a zip? Your settings, designs, profiles and add-ons carry over. You can delete the old folder afterwards.$\r$\n$\r$\nPress Install to begin."
!define MUI_FINISHPAGE_TITLE "${APP} is ready"
!define MUI_FINISHPAGE_TEXT "You'll find it in your Start menu. New versions show up inside the app, so you won't need this installer again."
!define MUI_FINISHPAGE_RUN "$INSTDIR\${APP}.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Open ${APP} now"
!define MUI_FINISHPAGE_SHOWREADME ""
!define MUI_FINISHPAGE_SHOWREADME_TEXT "Put an icon on my desktop"
!define MUI_FINISHPAGE_SHOWREADME_FUNCTION DesktopIcon
!define MUI_FINISHPAGE_NOREBOOTSUPPORT
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!define MUI_UNCONFIRMPAGE_TEXT_TOP "This removes the ${APP} program and its shortcuts. Your settings, designs and add-ons stay on this computer, in case you come back."
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Var Icon

; The picture the person picked for their shortcuts in Setup, or the app's own.
Function FindIcon
  StrCpy $Icon "$INSTDIR\${APP}.exe"
  FindFirst $0 $1 "$LOCALAPPDATA\${APP}\shortcut-*.ico"
  ${If} $1 != ""
    StrCpy $Icon "$LOCALAPPDATA\${APP}\$1"
  ${EndIf}
  FindClose $0
FunctionEnd

Function DesktopIcon
  Call FindIcon
  SetOutPath "$INSTDIR"
  CreateShortcut "$DESKTOP\${APP}.lnk" "$INSTDIR\${APP}.exe" "" "$Icon" 0 SW_SHOWNORMAL "" "Open ${APP}"
FunctionEnd

Function .onInit
  SetShellVarContext current
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
    MessageBox MB_ICONSTOP "${APP} needs 64-bit Windows 10 or 11." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

Section
  InitPluginsDir
  SetOutPath "$PLUGINSDIR"
  File "/oname=helper.exe" "${FILES}\${APP}.exe"
  ExecWait '"$PLUGINSDIR\helper.exe" /open' $0
  ${If} $0 == 0
    ExecWait '"$PLUGINSDIR\helper.exe" /busy "$INSTDIR"' $0
  ${EndIf}
  ${If} $0 != 0
    MessageBox MB_OKCANCEL|MB_ICONQUESTION "${APP} is running and has to close for a moment. If you're live, your overlay stops until you open it again, and a game world the app runs is closed.$\r$\n$\r$\nClose it now?" /SD IDOK IDOK close
    Abort "Nothing was changed."
    close:
    DetailPrint "Closing ${APP}..."
    ExecWait '"$PLUGINSDIR\helper.exe" /quit "$INSTDIR"' $0
    ${If} $0 != 0
      MessageBox MB_ICONSTOP "${APP} didn't close. Restart the computer and run this again. Nothing was changed." /SD IDOK
      Abort "Nothing was changed."
    ${EndIf}
  ${EndIf}

  ; Files from an earlier install. These two folders only ever hold the program.
  ${If} ${FileExists} "$INSTDIR\${APP}.exe"
    RMDir /r "$INSTDIR\app"
    RMDir /r "$INSTDIR\runtime"
  ${EndIf}
  SetOutPath "$INSTDIR"
  File /r "${FILES}\*.*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"

  Call FindIcon
  CreateShortcut "$SMPROGRAMS\${APP}.lnk" "$INSTDIR\${APP}.exe" "" "$Icon" 0 SW_SHOWNORMAL "" "Open ${APP}"
  ; No version here: the app updates itself, so it would soon be wrong.
  WriteRegStr HKCU "${KEY}" "DisplayName" "${APP}"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\${APP}.exe"
  WriteRegStr HKCU "${KEY}" "Publisher" "Avarice777"
  WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "URLInfoAbout" "https://github.com/USARM16A2/stream-hq-lite"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${KEY}" "EstimatedSize" ${SIZE}
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
SectionEnd

Section Uninstall
  SetShellVarContext current
  ${IfNot} ${FileExists} "$INSTDIR\${APP}.exe"
    Abort "${APP} isn't in this folder."
  ${EndIf}
  ExecWait '"$INSTDIR\${APP}.exe" /busy "$INSTDIR"' $0
  ${If} $0 != 0
    MessageBox MB_OKCANCEL|MB_ICONQUESTION "${APP} is running. Close it and remove it?" /SD IDOK IDOK close
    Abort "Nothing was removed."
    close:
    ExecWait '"$INSTDIR\${APP}.exe" /quit "$INSTDIR"' $0
    ${If} $0 != 0
      MessageBox MB_ICONSTOP "${APP} didn't close. Restart the computer and try again. Nothing was removed." /SD IDOK
      Abort "Nothing was removed."
    ${EndIf}
  ${EndIf}
  ExecWait '"$INSTDIR\${APP}.exe" /unlink "$INSTDIR"'
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\runtime"
  RMDir /r "$INSTDIR\tests"
  Delete "$INSTDIR\HANDOFF.md"
  Delete "$INSTDIR\Prompt for your AI assistant.txt"
  Delete "$INSTDIR\Start here.txt"
  Delete "$INSTDIR\${APP}.exe"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR" ; stays if someone put a file of their own in it
  DeleteRegKey HKCU "${KEY}"
SectionEnd
