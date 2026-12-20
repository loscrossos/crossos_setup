# CrossOS Setup — Fresh-OS Bootstrapper & Launcher for Windows 11
# Copy-paste into Windows PowerShell on a fresh Windows system:
#   irm https://raw.githubusercontent.com/loscrossos/crossos_setup/main/start_win.ps1 | iex

$ErrorActionPreference = "Stop"

$RawUrl    = "https://raw.githubusercontent.com/loscrossos/crossos_setup/main/start_win.ps1"
$RepoUrl   = "https://github.com/loscrossos/crossos_setup"
$ZipUrl    = "https://github.com/loscrossos/crossos_setup/archive/refs/heads/main.zip"
$TargetDir = "C:\shared\crossos_setup"

# 1. Auto-elevate via UAC if not already Administrator (forwards any CLI arguments like --cli / --no-browser / --port)
$ForwardedArgs = $args
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "CrossOS Setup: Requesting Administrator privileges..." -ForegroundColor Cyan
    $argTail = ($ForwardedArgs | ForEach-Object { '"' + ($_ -replace '"', '\"') + '"' }) -join ' '
    if ($PSCommandPath -and (Test-Path $PSCommandPath)) {
        $argList = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`"" + ($(if ($argTail) { " $argTail" } else { "" }))
        Start-Process powershell.exe -Verb RunAs -ArgumentList $argList
    } else {
        Start-Process powershell.exe -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -Command `"irm '$RawUrl' | iex`""
    }
    exit 0
}

[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

# 2. Locate or download repository
$AppRoot = $null
if ($PSScriptRoot -and (Test-Path (Join-Path $PSScriptRoot "crossos_app.py"))) {
    $AppRoot = $PSScriptRoot
} else {
    Write-Host "CrossOS Setup: Preparing repository in $TargetDir..." -ForegroundColor Cyan
    if (-not (Test-Path "C:\shared")) {
        New-Item -ItemType Directory -Path "C:\shared" -Force | Out-Null
    }
    $gitCmd = Get-Command git -ErrorAction SilentlyContinue
    if ((Test-Path (Join-Path $TargetDir ".git")) -and $gitCmd) {
        & git -C $TargetDir pull --ff-only 2>$null
    } elseif (-not (Test-Path (Join-Path $TargetDir "crossos_app.py"))) {
        if ($gitCmd) {
            & git clone $RepoUrl $TargetDir
        } else {
            Write-Host "CrossOS Setup: Downloading repository archive (no Git needed yet)..." -ForegroundColor Cyan
            $tmpZip = Join-Path $env:TEMP "crossos_setup_main.zip"
            $tmpExt = Join-Path $env:TEMP "crossos_setup_extract"
            if (Test-Path $tmpExt) { Remove-Item $tmpExt -Recurse -Force }
            Invoke-WebRequest -Uri $ZipUrl -OutFile $tmpZip -UseBasicParsing
            Expand-Archive -Path $tmpZip -DestinationPath $tmpExt -Force
            $inner = Get-ChildItem -Path $tmpExt -Directory | Select-Object -First 1
            if (Test-Path $TargetDir) { Remove-Item $TargetDir -Recurse -Force }
            Move-Item -Path $inner.FullName -Destination $TargetDir
            Remove-Item $tmpZip, $tmpExt -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
    $AppRoot = $TargetDir
}

# 3. Find a working Python 3 runtime (skip Windows Store stub) or download lightweight portable Python (~10 MB)
function Find-WorkingPython {
    $candidates = @()
    foreach ($name in @("python", "python3", "py")) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source -notlike "*\WindowsApps\*") {
            $candidates += $cmd.Source
        }
    }
    $candidates += Get-ChildItem "C:\Program Files\Python3*\python.exe" -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName }
    foreach ($exe in ($candidates | Select-Object -Unique)) {
        try {
            $ver = & $exe --version 2>&1 | Out-String
            if ($ver -match "Python 3\.") { return $exe }
        } catch {}
    }
    return $null
}

$PythonExe = Find-WorkingPython
if (-not $PythonExe) {
    $embedDir = Join-Path $env:TEMP "crossos_python_embed"
    $embedExe = Join-Path $embedDir "python.exe"
    if (-not (Test-Path $embedExe)) {
        $arch = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "arm64" } else { "amd64" }
        $pyUrl = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-$arch.zip"
        $pyZip = Join-Path $env:TEMP "python-embed-$arch.zip"
        Write-Host "CrossOS Setup: Fetching lightweight temporary Python runtime (~10 MB)..." -ForegroundColor Cyan
        Invoke-WebRequest -Uri $pyUrl -OutFile $pyZip -UseBasicParsing
        if (Test-Path $embedDir) { Remove-Item $embedDir -Recurse -Force }
        Expand-Archive -Path $pyZip -DestinationPath $embedDir -Force
        Remove-Item $pyZip -Force -ErrorAction SilentlyContinue
    }
    $PythonExe = $embedExe
}

Write-Host "CrossOS Setup: Launching Control Center..." -ForegroundColor Green
Set-Location $AppRoot
& $PythonExe (Join-Path $AppRoot "crossos_app.py") @ForwardedArgs
