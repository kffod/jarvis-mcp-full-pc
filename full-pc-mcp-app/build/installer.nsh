; 1.0 source installs (install.ps1) live in %LOCALAPPDATA%\Programs\Jarvis. This app's uninstaller deletes its whole
; folder, so warn before anyone installs on top of one.
!macro customInit
  ${if} ${FileExists} "$LOCALAPPDATA\Programs\Jarvis\jarvis_engine.py"
    MessageBox MB_OK|MB_ICONEXCLAMATION "Jarvis installed from source (install.ps1) is in $LOCALAPPDATA\Programs\Jarvis.$\r$\n$\r$\nChoose a different folder on the next page. Installing this app into that folder would delete the source copy when this app is uninstalled." /SD IDOK
  ${endIf}
!macroend

; Full PC MCP copies its Python runtime (several GB once the packages are in) to %LOCALAPPDATA%\Jarvis\runtime on first run.
; Remove it on a real uninstall, not when an update re-runs the uninstaller. Settings in %APPDATA%\Jarvis stay.
!macro customUnInstall
  ${ifNot} ${isUpdated}
    ; the phone helper (standby.py) runs from that runtime: without its id file it ends within a second or two
    Delete "$APPDATA\Jarvis\data\standby.id"
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Jarvis standby"
    Sleep 3000
    RMDir /r "$LOCALAPPDATA\Jarvis\runtime"
    RMDir "$LOCALAPPDATA\Jarvis"
  ${endIf}
!macroend
