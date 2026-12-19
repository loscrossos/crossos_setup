#!/bin/bash
# v1.1
# Silently install common desktop apps system-wide (/Applications) for all users on macOS.
# Run from an admin account (prompts once for sudo; keeps sudo alive for .pkg casks like TeamViewer & VeraCrypt/FUSE-T).

# Disable Homebrew interactive confirmation prompts (default ask mode since Homebrew 6.0+)
unset HOMEBREW_ASK
export HOMEBREW_NO_ASK=1
export HOMEBREW_NO_ENV_HINTS=1
export NONINTERACTIVE=1
export HOMEBREW_FORCE_BREWED_CURL=1

echo "CrossOS: Installing common apps for all users..."

# Authenticate once in this TTY and keep sudo ticket alive in the background (avoids mid-install prompts for .pkg casks)
sudo -v
( while true; do sleep 45; sudo -n true 2>/dev/null || exit 0; done ) &
SUDO_KA_PID=$!
trap 'kill "$SUDO_KA_PID" 2>/dev/null || true' EXIT

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

# Note: Run brew directly (without `script -q /dev/null`) so Homebrew shares this TTY's sudo timestamp
# and honors SUDO_ASKPASS if set, preventing TeamViewer / VeraCrypt (FUSE-T) .pkg installers from stalling.
install_cask() {
    local token="$1"
    local app_path="$2"
    if brew list --cask "$token" >/dev/null 2>&1; then
        brew upgrade --cask "$token"
    elif [ -n "$app_path" ] && [ -d "$app_path" ]; then
        brew install --cask --force "$token"
    else
        brew install --cask "$token"
    fi
}

# AUDACITY (with FFmpeg shared libraries enabled for all users)
"${SCRIPT_DIR}/installers/install_app_audacity.sh"

# FIREFOX
install_cask firefox "/Applications/Firefox.app"

# GIMP
install_cask gimp "/Applications/GIMP.app"

# KRITA
install_cask krita "/Applications/krita.app"

# LIBREOFFICE
install_cask libreoffice "/Applications/LibreOffice.app"

# MPV (Homebrew formula; the stolendata-mpv cask was disabled by Homebrew due to Gatekeeper code-signing rules)
brew install --formula mpv

# OBS STUDIO
install_cask obs "/Applications/OBS.app"

# PINTA
install_cask pinta "/Applications/Pinta.app"

# SIGNAL MESSENGER
install_cask signal "/Applications/Signal.app"

# TEAMVIEWER (pkg installer, requires admin)
install_cask teamviewer "/Applications/TeamViewer.app"

# VERACRYPT (uses kext-less FUSE-T cask so it installs silently without lowering macOS security;
# if the legacy macFUSE-based veracrypt cask is already installed, upgrade it instead)
if brew list --cask veracrypt >/dev/null 2>&1; then
    brew upgrade --cask veracrypt
else
    install_cask veracrypt-fuse-t "/Applications/VeraCrypt.app"
fi

# VLC
install_cask vlc "/Applications/VLC.app"

# VS CODE
install_cask visual-studio-code "/Applications/Visual Studio Code.app"

# KATE
install_cask kate "/Applications/kate.app"

echo "CrossOS: Common apps installation complete."
