

REM GIT
rem 66mb
%userprofile%\AppData\Local\Microsoft\WindowsApps\winget install --id Git.Git -e --silent --accept-package-agreements --accept-source-agreements --scope machine --source winget
rem support for large files in AI repos
%userprofile%\AppData\Local\Microsoft\WindowsApps\winget install --id HuggingFace.Git-Xet -e --silent --accept-package-agreements --accept-source-agreements --scope machine --source winget
rem fix git not making bash available
if not exist "c:\Program Files\Git\cmd\bash.exe" mklink "c:\Program Files\Git\cmd\bash.exe" "c:\Program Files\Git\bin\bash.exe"
if not exist "c:\Program Files\Git\cmd\sh.exe" mklink "c:\Program Files\Git\cmd\sh.exe" "c:\Program Files\Git\bin\sh.exe"
set "GIT_EXE=git"
if exist "C:\Program Files\Git\cmd\git.exe" set "GIT_EXE=C:\Program Files\Git\cmd\git.exe"
rem GIT compatibility
rem this command enables git to work in win-linux dual boot. Else it would think files are completely changed when one OS changes the line feeds that the other needs.
rem files checked out are not converted to windows format. files checked in are converted to linux format. Repo is kept in linux format
"%GIT_EXE%" config --system core.autocrlf input
rem this command enables long paths for git. else git refuses to work on paths longer than 260c on windows
"%GIT_EXE%" config --system core.longpaths true
rem GIT LFS initialize system-wide for all users
"%GIT_EXE%" lfs install --system
rem GIT XET initialize for current user (also run per-user in user_dev_install.bat)
where git-xet >nul 2>&1 && "%GIT_EXE%" xet install
