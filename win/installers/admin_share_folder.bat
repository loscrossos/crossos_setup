@echo off
rem v1.0
rem Make a directory accessible and writable to all logged-in Windows accounts (BUILTIN\Users),
rem enforce inheritable NTFS permissions for newly created files/subfolders, and sanitize existing files & Git repos.
rem
rem Usage:
rem   admin_share_folder.bat [directory]
rem   (defaults to C:\shared)

setlocal enabledelayedexpansion

REM ENSURE ADMIN MODE
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting administrator privileges...
    if "%~1"=="" (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    ) else (
        set "CROSSOS_ARG1=%~1"
        powershell -NoProfile -Command "$a = [char]34 + ($env:CROSSOS_ARG1 -replace [char]34,([string][char]92+[char]34)) + [char]34; Start-Process -FilePath '%~f0' -ArgumentList $a -Verb RunAs"
    )
    exit /b
)

set "TARGET_DIR=%~1"
if not defined TARGET_DIR set "TARGET_DIR=C:\shared"

rem Strip trailing backslash (unless drive root like C:\)
if "%TARGET_DIR:~-1%"=="\" if not "%TARGET_DIR:~2%"=="" set "TARGET_DIR=%TARGET_DIR:~0,-1%"

rem Safety guardrails: refuse drive roots and protected Windows system folders
if "%TARGET_DIR:~1%"==":\" goto :protected_dir
if "%TARGET_DIR:~1%"==":" goto :protected_dir
if /i "%TARGET_DIR%"=="C:\Windows" goto :protected_dir
if /i "%TARGET_DIR%"=="C:\Program Files" goto :protected_dir
if /i "%TARGET_DIR%"=="C:\Program Files (x86)" goto :protected_dir
if /i "%TARGET_DIR%"=="C:\Users" goto :protected_dir
if /i "%TARGET_DIR%"=="C:\ProgramData" goto :protected_dir

echo Configuring ^& sanitizing shared writable folder on Windows: %TARGET_DIR%

if not exist "%TARGET_DIR%" mkdir "%TARGET_DIR%"

rem Enable NTFS inheritance and grant BUILTIN\Users (*S-1-5-32-545) Modify (read/write/create/delete)
rem to the folder, all existing files/subfolders (/T), and all future files/subfolders ((OI)(CI))
icacls "%TARGET_DIR%" /inheritance:e /grant "*S-1-5-32-545:(OI)(CI)M" /T /C
if errorlevel 1 (
    echo Warning: icacls reported errors on one or more items.
)

rem Sanitize any Git repositories inside the shared folder to prevent dubious-ownership errors
set "CROSSOS_SHARE_TARGET=%TARGET_DIR%"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$git = Get-Command git -ErrorAction SilentlyContinue; if (-not $git -and (Test-Path 'C:\Program Files\Git\cmd\git.exe')) { $git = 'C:\Program Files\Git\cmd\git.exe' }; " ^
  "if ($git) { " ^
  "  $safe = @(& $git config --system --get-all safe.directory 2>$null); " ^
  "  Get-ChildItem -Path $env:CROSSOS_SHARE_TARGET -Directory -Force -Recurse -Depth 5 -Filter '.git' -ErrorAction SilentlyContinue | ForEach-Object { " ^
  "    $repo = $_.Parent.FullName; $repoUnix = ($repo -replace '\\','/'); " ^
  "    Write-Host ('  Sanitizing Git repo for multi-user access: ' + $repo); " ^
  "    & $git -C $repo config core.sharedRepository group 2>$null; " ^
  "    if (($safe -notcontains $repoUnix) -and ($safe -notcontains $repo) -and ($safe -notcontains '*')) { " ^
  "      & $git config --system --add safe.directory $repoUnix 2>$null; $safe += $repoUnix " ^
  "    } " ^
  "  } " ^
  "}"

echo Done! "%TARGET_DIR%" and all existing/future contents are now accessible and writable by all local Windows users.
exit /b 0

:protected_dir
echo Error: Refusing to recursively modify protected system directory: "%TARGET_DIR%"
exit /b 1
