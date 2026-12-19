@echo off
rem v1.0
rem Silently install common desktop apps system-wide for all users on Windows.
rem Must be run from an administrator account (auto-elevates via UAC if needed).

REM ENSURE ADMIN MODE
echo Checking for admin rights...
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo I am not admin... requesting rights...
    powershell -Command "Start-Process '%~f0' -Verb RunAs"
    exit /b
)
rem ensure working directory is the script's directory (UAC elevation defaults to C:\Windows\System32)
cd /d "%~dp0"

set "WINGET=%userprofile%\AppData\Local\Microsoft\WindowsApps\winget.exe"
if not exist "%WINGET%" set "WINGET=winget"

echo CrossOS: Installing common apps for all users...

REM AUDACITY (with FFmpeg enabled via existing installer_win_ffmpeg.bat)
call "%~dp0installers\installer_win_audacity.bat"

REM FIREFOX
call :install_machine Mozilla.Firefox

REM GIMP
call :install_machine GIMP.GIMP.3

REM KRITA
call :install_machine KDE.Krita

REM LIBREOFFICE
call :install_machine TheDocumentFoundation.LibreOffice

REM MPV
call :install_machine shinchiro.mpv

REM OBS STUDIO
call :install_machine OBSProject.OBSStudio

REM PINTA
call :install_machine Pinta.Pinta

REM SIGNAL MESSENGER (machine-wide into Program Files + All Users Start Menu shortcut)
call "%~dp0installers\installer_win_signal.bat"

REM TEAMVIEWER
call :install_machine TeamViewer.TeamViewer

REM VERACRYPT
call :install_machine IDRIX.VeraCrypt

REM VLC
call :install_machine VideoLAN.VLC

REM VS CODE
call :install_machine Microsoft.VisualStudioCode

REM KATE
call :install_machine KDE.Kate

rem Fix WinGet portable package permissions for non-admin users (winget cli issue 4172)
if exist "C:\Program Files\WinGet\Packages" (
    icacls "C:\Program Files\WinGet\Packages\*" /grant "*S-1-5-32-545:(RX)" >nul 2>&1
)

echo CrossOS: Common apps installation complete.
exit /b 0

:install_machine
set "PKG_ID=%~1"
echo.
echo === Installing %PKG_ID% ===
"%WINGET%" install --id=%PKG_ID% -e --silent --accept-package-agreements --accept-source-agreements --scope machine --source winget
"%WINGET%" list --id=%PKG_ID% -e >nul 2>&1
if %errorlevel% neq 0 (
    echo Machine-scope manifest unavailable for %PKG_ID%, retrying with default scope...
    "%WINGET%" install --id=%PKG_ID% -e --silent --accept-package-agreements --accept-source-agreements --source winget
)
exit /b 0
