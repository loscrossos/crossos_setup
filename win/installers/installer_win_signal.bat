@echo off
setlocal

echo CrossOS: Installing Signal Desktop for all users...

set "SIGNAL_DIR=C:\Program Files\Signal"

rem Signal's NSIS installer defaults to per-user AppData; /S /D=... installs machine-wide into Program Files.
rem Note: In NSIS, /S is case-sensitive and /D= must be last with no quotes around the path.
%userprofile%\AppData\Local\Microsoft\WindowsApps\winget install --id=OpenWhisperSystems.Signal -e --silent --accept-package-agreements --accept-source-agreements --override "/S /D=C:\Program Files\Signal" --source winget

if exist "%SIGNAL_DIR%\Signal.exe" (
    icacls "%SIGNAL_DIR%" /grant "*S-1-5-32-545:(OI)(CI)(RX)" /T >nul 2>&1

    rem Create an All Users Start Menu shortcut so every local account can launch Signal
    powershell -NoProfile -ExecutionPolicy Bypass -Command "$ws = New-Object -ComObject WScript.Shell; $sc = $ws.CreateShortcut('C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Signal.lnk'); $sc.TargetPath = 'C:\Program Files\Signal\Signal.exe'; $sc.WorkingDirectory = 'C:\Program Files\Signal'; $sc.IconLocation = 'C:\Program Files\Signal\Signal.exe,0'; $sc.Save()"
    echo CrossOS: Signal Desktop installed to %SIGNAL_DIR% for all users.
) else (
    echo CrossOS: Warning - Signal.exe not found at %SIGNAL_DIR%; check installation status.
)

endlocal
