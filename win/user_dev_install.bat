@echo off
REM show file extensions
REM  only current user
reg add "HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced" /v "HideFileExt" /t REG_DWORD /d 0 /f

REM configure git-xet for this user account if installed (writes to ~/.gitconfig)
where git-xet >nul 2>&1 && git xet install

REM Per-user AI coding CLIs (installed per-user so built-in auto-updates work without admin rights)
echo Installing Claude Code CLI (per-user)...
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { irm https://claude.ai/install.ps1 | iex } catch { Write-Warning ('Claude Code CLI install failed: ' + $_) }"

echo Installing Google Antigravity CLI (agy, per-user)...
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { irm https://antigravity.google/cli/install.ps1 | iex } catch { Write-Warning ('Antigravity CLI (agy) install failed: ' + $_) }"

echo Installing OpenCode CLI (per-user)...
set "OPENCODE_INSTALLED=0"
if exist "%LOCALAPPDATA%\Microsoft\WindowsApps\winget.exe" (
    "%LOCALAPPDATA%\Microsoft\WindowsApps\winget.exe" install --id=Anomaly.OpenCode -e --silent --accept-package-agreements --accept-source-agreements --scope user --source winget
    if not errorlevel 1 set "OPENCODE_INSTALLED=1"
)
if "%OPENCODE_INSTALLED%"=="0" (
    where opencode >nul 2>&1 && set "OPENCODE_INSTALLED=1"
)
if "%OPENCODE_INSTALLED%"=="0" (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $arch = if ([Environment]::Is64BitOperatingSystem) { if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'arm64' } else { 'x64' } } else { 'x64' }; $rel = Invoke-RestMethod -Uri 'https://api.github.com/repos/anomalyco/opencode/releases/latest' -Headers @{ 'User-Agent' = 'CrossOS-Setup' }; $asset = $rel.assets | Where-Object { $_.name -match ('opencode-windows-' + $arch + '\.zip$') } | Select-Object -First 1; if (-not $asset) { $asset = $rel.assets | Where-Object { $_.name -match 'windows.*x64.*\.zip$' -and $_.name -notmatch 'desktop' } | Select-Object -First 1 }; if (-not $asset) { throw 'No Windows OpenCode CLI zip found in latest release.' }; $dest = Join-Path $env:USERPROFILE '.local\bin'; New-Item -ItemType Directory -Force -Path $dest | Out-Null; $tmp = Join-Path $env:TEMP ('opencode_' + [Guid]::NewGuid().ToString('N')); New-Item -ItemType Directory -Force -Path $tmp | Out-Null; $zip = Join-Path $tmp 'opencode.zip'; Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $zip -UseBasicParsing; Expand-Archive -Path $zip -DestinationPath $tmp -Force; $exe = Get-ChildItem -Path $tmp -Recurse -Filter 'opencode.exe' | Select-Object -First 1; if (-not $exe) { throw 'opencode.exe not found in archive.' }; Copy-Item -Path $exe.FullName -Destination (Join-Path $dest 'opencode.exe') -Force; Remove-Item -Path $tmp -Recurse -Force -ErrorAction SilentlyContinue; $uPath = [Environment]::GetEnvironmentVariable('Path', 'User'); if (-not $uPath) { $uPath = '' }; $parts = $uPath -split ';' | Where-Object { $_ -ne '' }; if ($parts -notcontains $dest) { [Environment]::SetEnvironmentVariable('Path', (($parts + $dest) -join ';'), 'User') }; Write-Host ('Installed OpenCode CLI to ' + (Join-Path $dest 'opencode.exe')) } catch { Write-Warning ('OpenCode CLI install failed: ' + $_) }"
)




rem setup code and codium with plugins


if exist "C:\Program Files\Microsoft VS Code\bin\code.cmd" (
    echo Code Extensions
    rem install extensions
    rem --list-extensions
    rem --uninstall-extension
    rem --disable-extensions

    echo code: python highlighting
    call "C:\Program Files\Microsoft VS Code\bin\code" --install-extension ms-python.python
    echo code: intelligence an autocomlete
    call "C:\Program Files\Microsoft VS Code\bin\code" --install-extension ms-python.vscode-pylance
    echo code: display mermaid text definitions as diagrams
    call "C:\Program Files\Microsoft VS Code\bin\code"  --install-extension bierner.markdown-mermaid
    echo code: autoindent
    call "C:\Program Files\Microsoft VS Code\bin\code" --install-extension KevinRose.vsc-python-indent
    echo code: code intelligence for toml: colors, validation
    call "C:\Program Files\Microsoft VS Code\bin\code" --install-extension tamasfe.even-better-toml
    echo code: autocreate documentation strings if you start to type a comment directly under a function
    call "C:\Program Files\Microsoft VS Code\bin\code" --install-extension njpwerner.autodocstring
    echo code: graphically see git and perform actions on it
    call "C:\Program Files\Microsoft VS Code\bin\code" --install-extension mhutchie.git-graph
    echo code: manage docker containers
    call "C:\Program Files\Microsoft VS Code\bin\code" --install-extension ms-azuretools.vscode-docker
    rem linter: formats code to standards and shows erros in code
    rem call "C:\Program Files\Microsoft VS Code\bin\code" --install-extension charliermarsh.ruff
    echo code: show the latest version of a library when browsing dependencie
    call "C:\Program Files\Microsoft VS Code\bin\code" --install-extension pflannery.vscode-versionlens
)


REM extensions are per user! therefore no admin script will work

if exist "C:\Program Files\VSCodium\bin\codium.cmd" (
    echo codium extensions
    rem install extensions
    rem --list-extensions
    rem --uninstall-extension
    rem --disable-extensions
    echo codium: display mermaid text definitions as diagrams
    call "C:\Program Files\VSCodium\bin\codium" --install-extension bierner.markdown-mermaid
    rem linter: formats code to standards and shows erros in code
    rem call "C:\Program Files\VSCodium\bin\codium" --install-extension charliermarsh.ruff
    echo codium:  autoindent
    call "C:\Program Files\VSCodium\bin\codium" --install-extension KevinRose.vsc-python-indent
    echo codium:  graphically see git and perform actions on it
    call "C:\Program Files\VSCodium\bin\codium" --install-extension mhutchie.git-graph
    echo codium:  manage docker containers
    call "C:\Program Files\VSCodium\bin\codium" --install-extension ms-azuretools.vscode-docker
    echo codium:  python highlighting
    call "C:\Program Files\VSCodium\bin\codium" --install-extension ms-python.python
    echo codium:  autocreate documentation strings if you start to type a comment directly under a function
    call "C:\Program Files\VSCodium\bin\codium" --install-extension njpwerner.autodocstring
    echo codium:  code intelligence for toml: colors, validation
    call "C:\Program Files\VSCodium\bin\codium" --install-extension tamasfe.even-better-toml

    echo codium:  code intelligence an autocomlete. try to install if the licence ever allows it
    call "C:\Program Files\VSCodium\bin\codium" --install-extension ms-python.vscode-pylance
    echo codium:  replacement for pylance on codium as pylances EULA does not allow it on codium
    call "C:\Program Files\VSCodium\bin\codium" --install-extension ms-pyright.pyright
    echo codium:  show the latest version of a library when browsing dependencies
    call "C:\Program Files\VSCodium\bin\codium" --install-extension pflannery.vscode-versionlens
)



