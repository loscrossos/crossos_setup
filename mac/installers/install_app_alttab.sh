#!/bin/bash
# Silently install (or upgrade to) the latest version of AltTab (Windows-like Alt+Tab switcher for macOS).
# Source: https://github.com/lwouis/alt-tab-macos

# Disable Homebrew interactive confirmation prompts (default ask mode since Homebrew 6.0+)
unset HOMEBREW_ASK
export HOMEBREW_NO_ASK=1
export HOMEBREW_NO_ENV_HINTS=1
export NONINTERACTIVE=1

if brew list --cask alt-tab >/dev/null 2>&1; then
    script -q /dev/null brew upgrade --cask alt-tab
elif [ -d "/Applications/AltTab.app" ]; then
    script -q /dev/null brew install --cask --force alt-tab
else
    script -q /dev/null brew install --cask alt-tab
fi

# Pre-configure AltTab for all users (auto-start at login, skip first-launch wizard, strip quarantine)
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
CONFIG_SCRIPT="$SCRIPT_DIR/../settings/admin_configure_alttab.sh"
if [ -f "$CONFIG_SCRIPT" ]; then
    bash "$CONFIG_SCRIPT" || true
fi
