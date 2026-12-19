#!/bin/bash
# v1.0
# Install common desktop apps system-wide for all users (snap-free Linux setup).
# Run from an admin account (the script prompts for sudo when needed).

export DEBIAN_FRONTEND=noninteractive
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "CrossOS: Installing common apps for all users..."
sudo apt update

# AUDACITY (with FFmpeg enabled)
"${SCRIPT_DIR}/installers/install_app_audacity.sh"

# FIREFOX (.deb from Mozilla apt repo, snap-free)
"${SCRIPT_DIR}/installers/install_app_firefox.sh"

# GIMP
"${SCRIPT_DIR}/installers/install_app_gimp.sh"

# KRITA
"${SCRIPT_DIR}/installers/install_app_krita.sh"

# LIBREOFFICE
"${SCRIPT_DIR}/installers/install_app_libreoffice.sh"

# MPV
"${SCRIPT_DIR}/installers/install_app_mpv.sh"

# OBS STUDIO
"${SCRIPT_DIR}/installers/install_app_obs.sh"

# PINTA
"${SCRIPT_DIR}/installers/install_app_pinta.sh"

# SIGNAL MESSENGER
"${SCRIPT_DIR}/installers/install_app_signalmessenger.sh"

# TEAMVIEWER
"${SCRIPT_DIR}/installers/install_app_teamviewer.sh"

# VERACRYPT
"${SCRIPT_DIR}/installers/install_app_veracrypt.sh"

# VLC
"${SCRIPT_DIR}/installers/install_app_vlc.sh"

# VS CODE
"${SCRIPT_DIR}/installers/install_app_vscode.sh"

# KATE
"${SCRIPT_DIR}/installers/install_app_kate.sh"

# WINDOWS-STYLE TASK SWITCHER BY DEFAULT FOR ALL USERS (GNOME & KDE)
"${SCRIPT_DIR}/settings/admin_set_windows_taskswitcher.sh"

echo "CrossOS: Common apps installation complete."
