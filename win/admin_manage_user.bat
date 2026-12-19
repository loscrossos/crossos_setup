@echo off
rem v1.0
rem Create (with automatic Windows account debloating) or delete a standard local user account on Windows.
rem Must be run from an administrator account (auto-elevates via UAC if needed).
rem
rem Usage:
rem   admin_manage_user.bat create <username> <password>
rem   admin_manage_user.bat delete <username>
rem   admin_manage_user.bat   (interactive mode)

setlocal enabledelayedexpansion

REM ENSURE ADMIN MODE
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting administrator privileges...
    if "%~1"=="" (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    ) else (
        set "CROSSOS_ARG1=%~1"
        set "CROSSOS_ARG2=%~2"
        set "CROSSOS_ARG3=%~3"
        powershell -NoProfile -Command "$a = @($env:CROSSOS_ARG1,$env:CROSSOS_ARG2,$env:CROSSOS_ARG3) | Where-Object { $_ -ne '' } | ForEach-Object { [char]34 + ($_ -replace [char]34,([string][char]92+[char]34)) + [char]34 }; Start-Process -FilePath '%~f0' -ArgumentList ($a -join ' ') -Verb RunAs"
    )
    exit /b
)
cd /d "%~dp0"

set "ACTION=%~1"
set "TARGET_USER=%~2"
set "TARGET_PASS=%~3"

if not defined ACTION (
    echo CrossOS Windows User Management
    set /p "ACTION=Action (create/delete): "
)

if /i "%ACTION%"=="create" goto :do_create
if /i "%ACTION%"=="delete" goto :do_delete

echo Error: Invalid action "%ACTION%". Use "create" or "delete".
echo Usage:
echo   %~nx0 create ^<username^> [password]
echo   %~nx0 delete ^<username^>
exit /b 1

:do_create
if not defined TARGET_USER (
    set /p "TARGET_USER=Username: "
)
if not defined TARGET_USER (
    echo Error: Username cannot be empty.
    exit /b 1
)

if not defined TARGET_PASS (
    for /f "usebackq delims=" %%p in (`powershell -NoProfile -Command "$p1 = Read-Host 'Password' -AsSecureString; $p2 = Read-Host 'Confirm password' -AsSecureString; $b1 = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($p1)); $b2 = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($p2)); if ($b1 -ne $b2) { exit 2 }; Write-Output $b1"`) do set "TARGET_PASS=%%p"
    if !errorlevel! equ 2 (
        echo Error: Passwords do not match.
        exit /b 1
    )
)
if not defined TARGET_PASS (
    echo Error: Password cannot be empty.
    exit /b 1
)

net user "%TARGET_USER%" >nul 2>&1
if %errorlevel% equ 0 (
    echo Error: User "%TARGET_USER%" already exists.
    exit /b 1
)

echo.
echo [1/3] Debloating provisioned Windows apps and Default User profile so new accounts start clean...

rem Disable Windows Consumer Features / silent bloat app re-installation system-wide
reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\CloudContent" /f /t REG_DWORD /v "DisableWindowsConsumerFeatures" /d 1 >nul
reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\CloudContent" /f /t REG_DWORD /v "DisableSoftLanding" /d 1 >nul

rem Skip the Windows first-login "Choose privacy settings" OOBE wizard & minimize telemetry system-wide
reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\OOBE" /f /t REG_DWORD /v "DisablePrivacyExperience" /d 1 >nul
reg add "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\OOBE" /f /t REG_DWORD /v "PrivacyConsentStatus" /d 1 >nul
reg add "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\OOBE" /f /t REG_DWORD /v "SkipUserOOBE" /d 1 >nul
reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection" /f /t REG_DWORD /v "AllowTelemetry" /d 0 >nul
reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection" /f /t REG_DWORD /v "DoNotShowFeedbackNotifications" /d 1 >nul
reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\System" /f /t REG_DWORD /v "EnableActivityFeed" /d 0 >nul
reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\System" /f /t REG_DWORD /v "PublishUserActivities" /d 0 >nul
reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\System" /f /t REG_DWORD /v "UploadUserActivities" /d 0 >nul

rem Remove provisioned AppX bloatware packages system-wide (aligned with winuser_account_debloat.bat)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$bloat = @('Clipchamp.Clipchamp','Microsoft.BingNews','Microsoft.BingSearch','Microsoft.BingWeather','Microsoft.Copilot','Microsoft.GamingApp','Microsoft.GetHelp','Microsoft.Getstarted','Microsoft.MicrosoftOfficeHub','Microsoft.MicrosoftSolitaireCollection','Microsoft.MicrosoftStickyNotes','Microsoft.OutlookForWindows','Microsoft.Paint','Microsoft.People','Microsoft.PowerAutomateDesktop','Microsoft.StartExperiencesApp','Microsoft.Todos','Microsoft.WindowsCamera','Microsoft.WindowsFeedbackHub','Microsoft.Xbox.TCUI','Microsoft.XboxApp','Microsoft.XboxGameOverlay','Microsoft.XboxGamingOverlay','Microsoft.XboxIdentityProvider','Microsoft.XboxSpeechToTextOverlay','Microsoft.YourPhone','Microsoft.ZuneMusic','Microsoft.ZuneVideo','MicrosoftCorporationII.QuickAssist','MicrosoftTeams','MSTeams','MicrosoftWindows.Client.WebExperience');" ^
  "Get-AppxProvisionedPackage -Online | Where-Object { $n = $_.DisplayName; $bloat | Where-Object { $n -like ('*' + $_ + '*') } } | ForEach-Object { Write-Host ('  Removing provisioned package: ' + $_.DisplayName); Remove-AppxProvisionedPackage -Online -PackageName $_.PackageName -ErrorAction SilentlyContinue | Out-Null }"

rem Stage winuser_account_debloat.bat in ProgramData so newly created standard accounts can run it once at first login
set "DEBLOAT_SRC=%~dp0..\winuser_account_debloat.bat"
set "DEBLOAT_DST_DIR=C:\ProgramData\crossos_setup"
set "DEBLOAT_DST=%DEBLOAT_DST_DIR%\winuser_account_debloat.bat"
if exist "%DEBLOAT_SRC%" (
    if not exist "%DEBLOAT_DST_DIR%" mkdir "%DEBLOAT_DST_DIR%"
    copy /Y "%DEBLOAT_SRC%" "%DEBLOAT_DST%" >nul
    icacls "%DEBLOAT_DST_DIR%" /grant "*S-1-5-32-545:(OI)(CI)(RX)" >nul 2>&1
)

rem Configure C:\Users\Default\NTUSER.DAT so newly created accounts inherit debloated defaults
reg load HKU\CrossOSDefaultUser "C:\Users\Default\NTUSER.DAT" >nul 2>&1
if %errorlevel% equ 0 (
    rem Remove OneDrive auto-setup for new users
    reg delete "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\Run" /v "OneDriveSetup" /f >nul 2>&1
    rem Disable GameDVR / GameBar prompts (matches winuser_account_debloat.bat)
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\GameDVR" /f /t REG_DWORD /v "AppCaptureEnabled" /d 0 >nul
    reg add "HKU\CrossOSDefaultUser\System\GameConfigStore" /f /t REG_DWORD /v "GameDVR_Enabled" /d 0 >nul
    rem Disable silent/preinstalled consumer apps & first-login welcome/suggestions
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager" /f /t REG_DWORD /v "SilentInstalledAppsEnabled" /d 0 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager" /f /t REG_DWORD /v "PreInstalledAppsEnabled" /d 0 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager" /f /t REG_DWORD /v "OemPreInstalledAppsEnabled" /d 0 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager" /f /t REG_DWORD /v "ContentDeliveryAllowed" /d 0 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager" /f /t REG_DWORD /v "SubscribedContent-310093Enabled" /d 0 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager" /f /t REG_DWORD /v "SubscribedContent-338389Enabled" /d 0 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager" /f /t REG_DWORD /v "SubscribedContent-338393Enabled" /d 0 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager" /f /t REG_DWORD /v "SubscribedContent-353694Enabled" /d 0 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager" /f /t REG_DWORD /v "SubscribedContent-353696Enabled" /d 0 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager" /f /t REG_DWORD /v "SystemPaneSuggestionsEnabled" /d 0 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\UserProfileEngagement" /f /t REG_DWORD /v "ScoobeSystemSettingEnabled" /d 0 >nul
    rem Privacy-first defaults (Advertising ID, Tailored Experiences, Location, Speech, Inking/Typing, App Tracking, Feedback all OFF)
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\AdvertisingInfo" /f /t REG_DWORD /v "Enabled" /d 0 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\Privacy" /f /t REG_DWORD /v "TailoredExperiencesWithDiagnosticDataEnabled" /d 0 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\location" /f /t REG_SZ /v "Value" /d "Deny" >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Speech_OneCore\Settings\OnlineSpeechPrivacy" /f /t REG_DWORD /v "HasAccepted" /d 0 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\InputPersonalization" /f /t REG_DWORD /v "RestrictImplicitInkCollection" /d 1 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\InputPersonalization" /f /t REG_DWORD /v "RestrictImplicitTextCollection" /d 1 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\InputPersonalization\TrainedDataStore" /f /t REG_DWORD /v "HarvestContacts" /d 0 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Personalization\Settings" /f /t REG_DWORD /v "AcceptedPrivacyPolicy" /d 0 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Siuf\Rules" /f /t REG_DWORD /v "NumberOfSIUFInPeriod" /d 0 >nul
    rem Show file extensions and disable app launch tracking by default
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced" /f /t REG_DWORD /v "HideFileExt" /d 0 >nul
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced" /f /t REG_DWORD /v "Start_TrackProgs" /d 0 >nul
    rem Schedule one-time per-user debloat script on first login to remove any remaining user-scope bloat
    if exist "%DEBLOAT_DST%" (
        reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\RunOnce" /f /t REG_SZ /v "CrossOSAccountDebloat" /d "cmd /c \"%DEBLOAT_DST%\"" >nul
    )
    reg unload HKU\CrossOSDefaultUser >nul 2>&1
) else (
    echo Warning: Could not load Default User registry hive; provisioned debloat still applied.
)

echo.
echo [2/3] Creating standard Windows local user "%TARGET_USER%"...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$sec = ConvertTo-SecureString $env:TARGET_PASS -AsPlainText -Force;" ^
  "New-LocalUser -Name $env:TARGET_USER -Password $sec -PasswordNeverExpires -ErrorAction Stop | Out-Null;" ^
  "$usersGrp = (New-Object System.Security.Principal.SecurityIdentifier('S-1-5-32-545')).Translate([System.Security.Principal.NTAccount]).Value.Split('\')[-1];" ^
  "Add-LocalGroupMember -Group $usersGrp -Member $env:TARGET_USER -ErrorAction Stop"
if %errorlevel% neq 0 (
    echo Error: Failed to create user "%TARGET_USER%".
    exit /b 1
)

echo.
echo [3/3] Done! User "%TARGET_USER%" created as a standard debloated account.
echo       Remaining per-user bloat cleanup (winuser_account_debloat.bat) will also run automatically on first login.
exit /b 0

:do_delete
if not defined TARGET_USER (
    set /p "TARGET_USER=Username to delete: "
)
if not defined TARGET_USER (
    echo Error: Username cannot be empty.
    exit /b 1
)

rem Protect built-in and current admin accounts
if /i "%TARGET_USER%"=="Administrator" goto :protected
if /i "%TARGET_USER%"=="Guest" goto :protected
if /i "%TARGET_USER%"=="DefaultAccount" goto :protected
if /i "%TARGET_USER%"=="WDAGUtilityAccount" goto :protected
if /i "%TARGET_USER%"=="SYSTEM" goto :protected
if /i "%TARGET_USER%"=="%USERNAME%" goto :protected

net user "%TARGET_USER%" >nul 2>&1
if %errorlevel% neq 0 (
    echo Error: User "%TARGET_USER%" does not exist.
    exit /b 1
)

echo Deleting local user "%TARGET_USER%" and removing their user profile...

rem Capture SID before deleting the account so Win32_UserProfile cleanup matches even if profile path differs
for /f "usebackq delims=" %%s in (`powershell -NoProfile -ExecutionPolicy Bypass -Command "(Get-LocalUser -Name $env:TARGET_USER -ErrorAction SilentlyContinue).SID.Value"`) do set "TARGET_SID=%%s"

powershell -NoProfile -ExecutionPolicy Bypass -Command "Remove-LocalUser -Name $env:TARGET_USER -ErrorAction Stop"
if %errorlevel% neq 0 (
    echo Error: Failed to delete user "%TARGET_USER%".
    exit /b 1
)

if defined TARGET_SID (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-CimInstance -ClassName Win32_UserProfile | Where-Object { $_.SID -eq $env:TARGET_SID -and -not $_.Special } | Remove-CimInstance -ErrorAction SilentlyContinue"
) else (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-CimInstance -ClassName Win32_UserProfile | Where-Object { $_.LocalPath -ieq ('C:\Users\' + $env:TARGET_USER) -and -not $_.Special } | Remove-CimInstance -ErrorAction SilentlyContinue"
)

echo User "%TARGET_USER%" deleted successfully.
exit /b 0

:protected
echo Error: Refusing to delete protected or currently active account "%TARGET_USER%".
exit /b 1
