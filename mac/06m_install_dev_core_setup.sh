#!/bin/bash
#v1.1
sudo echo installing crossos developer setup

#DEV Mode not needed on macOS

# Disable Homebrew interactive confirmation prompts (default ask mode since Homebrew 6.0+)
unset HOMEBREW_ASK
export HOMEBREW_NO_ASK=1
export HOMEBREW_NO_ENV_HINTS=1
export NONINTERACTIVE=1

#EXTEND SLEEP SETTINGS
#sleep time to 8h so we can compile long projects over night if needed
sudo pmset -c sleep 480
#to check settings uncomment next line
# pmset -g
#screen sleep after 30 minutes
sudo pmset -c displaysleep 30


#MOUSE SCROLL DIRECTION (WINDOWS STYLE FOR ALL USERS)
"$(dirname "$0")/settings/admin_mouse_scroll_windows.sh"


#AUTO-HIDE TOP MENU BAR (FOR ALL USERS)
"$(dirname "$0")/settings/admin_autohide_menubar.sh"


#ALT-TAB (WINDOWS-LIKE WINDOW SWITCHER FOR ALL USERS)
"$(dirname "$0")/installers/install_app_alttab.sh"


#COMPILER TOOLS
#compiler was installed by brew already. cmake is missing
script -q /dev/null brew install --formula cmake


#GPU
#Drivers not needed for mac


#CUDA
#not available for mac

sudo --validate
#PYTHON
#python@3.9 was disabled in Homebrew on 2026-10-15
#python@3.10 is deprecated upstream (scheduled disable 2027-10-01); install separately so it cannot block newer versions
script -q /dev/null brew install --formula python@3.10

sudo --validate
#PYTHON
#install python3 (current Homebrew default) so /opt/homebrew/bin/python3 exists for the python shortcut
script -q /dev/null brew install --formula python@3.11 python@3.12 python@3.13 python@3.14 python3

#make the python command available on systems that don't have python2 installed.
# Get macOS version and architecture and compare it as number(e.g., 12.4 -> 1204). 12.4 is the first version witout python2.
#with this we apply changes depending on architecture and OS version.
version=$(sw_vers -productVersion)
arch=$(uname -m)
ver_major=$(echo "$version" | cut -d '.' -f1)
ver_minor=$(echo "$version" | cut -d '.' -f2)
ver_number=$((10#$ver_major * 100 + 10#${ver_minor:-0}))
if [ "$ver_number" -ge 1204 ]; then
if [ "$arch" = "arm64" ]; then
#ARM START has python3 only on ARM
# install a python3 to python link. so you can simply type python. out of 2 alternatives we use the brew directory
if [ ! -e /opt/homebrew/bin/python ]; then
  if [ -e /opt/homebrew/bin/python3 ]; then
    echo "Apple Silicon (arm64): installing python shortcut"
    sudo ln -s /opt/homebrew/bin/python3 /opt/homebrew/bin/python
  else
    echo "Apple Silicon (arm64): /opt/homebrew/bin/python3 not found, skipping python shortcut"
  fi
else
  echo "Apple Silicon (arm64): python shortcut was already installed"
fi
#ARM END
elif [ "$arch" = "x86_64" ]; then
#X86 START has python3 only on x86
if [ ! -e /usr/local/bin/python ]; then
  if [ -e /usr/local/bin/python3 ]; then
    echo "Intel (x86_64): installing python shortcut"
    sudo ln -s /usr/local/bin/python3 /usr/local/bin/python
  else
    echo "Intel (x86_64): /usr/local/bin/python3 not found, skipping python shortcut"
  fi
else
  echo "Intel (x86_64): python shortcut was already installed"
fi
#x86 END
fi
fi



#WGET
script -q /dev/null brew install wget


#CURL
#comes pre installed but in an older version that does not work with brew anymore on big sur.
script -q /dev/null brew install curl


#GIT
#force to checkin in linux/mac LF style across all users
sudo git config --system core.autocrlf input

# git xet is a plugin for git to support large files in repos such as AI models
script -q /dev/null brew install git-xet
git xet install

#GIT LFS
script -q /dev/null brew install git-lfs
sudo git lfs install --system


#GITHUB CLI
script -q /dev/null brew install gh


#FFMPEG
#curl was already installed above; force brewed curl if system curl is too old
export HOMEBREW_FORCE_BREWED_CURL=1
script -q /dev/null brew install ffmpeg


#ESPEAKNG
script -q /dev/null brew install espeak-ng


#SILVERSEARCHER ultra fast code search tool
# from https://github.com/ggreer/the_silver_searcher
script -q /dev/null brew install the_silver_searcher
