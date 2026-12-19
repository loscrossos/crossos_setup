@echo off
setlocal enabledelayedexpansion

echo CrossOS: Installing Audacity with FFmpeg enabled for all users...

rem 1. Install shared FFmpeg using the existing CrossOS FFmpeg installer
call "%~dp0installer_win_ffmpeg.bat"

rem 2. Install Audacity machine-wide for all users
%userprofile%\AppData\Local\Microsoft\WindowsApps\winget install --id=Audacity.Audacity -e --silent --accept-package-agreements --accept-source-agreements --scope machine --source winget

rem 3. Expose FFmpeg shared DLLs at Audacity's default auto-detect path (C:\Program Files\FFmpeg for Audacity)
set "LINKS_DIR=C:\Program Files\WinGet\Links"
set "FFMPEG_LINK=%LINKS_DIR%\ffmpeg.exe"
set "AUDACITY_FFMPEG_DIR=C:\Program Files\FFmpeg for Audacity"
set "FFMPEG_BIN_DIR="

if exist "%FFMPEG_LINK%" (
    for /f "tokens=2 delims=[]" %%a in ('dir "%FFMPEG_LINK%" ^| find "SYMLINK"') do (
        set "FFMPEG_TARGET=%%a"
    )
    if defined FFMPEG_TARGET (
        for %%a in ("!FFMPEG_TARGET!") do set "FFMPEG_BIN_DIR=%%~dpa"
        if "!FFMPEG_BIN_DIR:~-1!"=="\" set "FFMPEG_BIN_DIR=!FFMPEG_BIN_DIR:~0,-1!"
    )
)

if not defined FFMPEG_BIN_DIR (
    if exist "%LINKS_DIR%" set "FFMPEG_BIN_DIR=%LINKS_DIR%"
)

if defined FFMPEG_BIN_DIR (
    if exist "!FFMPEG_BIN_DIR!" (
        if exist "%AUDACITY_FFMPEG_DIR%" (
            rem Remove stale symlink/junction so it always points to the current FFmpeg version
            rmdir "%AUDACITY_FFMPEG_DIR%" >nul 2>&1
        )
        if not exist "%AUDACITY_FFMPEG_DIR%" (
            echo Linking "%AUDACITY_FFMPEG_DIR%" -> "!FFMPEG_BIN_DIR!"
            mklink /D "%AUDACITY_FFMPEG_DIR%" "!FFMPEG_BIN_DIR!" >nul
        )
        icacls "!FFMPEG_BIN_DIR!" /grant "*S-1-5-32-545:(OI)(CI)(RX)" /T >nul 2>&1
    )
) else (
    echo Warning: Could not locate FFmpeg shared bin directory for Audacity.
)

echo CrossOS: Audacity + FFmpeg installation complete.
endlocal
