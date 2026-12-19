#!/bin/bash
# Automatically hide and show the macOS top menu bar (Always: Desktop & Full Screen) globally for all users.
# Run as an admin user (the script will prompt for sudo when needed).

# 1. Set system-wide defaults (applies to newly created users and users without per-user overrides)
sudo defaults write /Library/Preferences/.GlobalPreferences _HIHideMenuBar -bool true
sudo defaults write /Library/Preferences/.GlobalPreferences AppleMenuBarVisibleInFullscreen -bool false
sudo chmod 0644 /Library/Preferences/.GlobalPreferences.plist 2>/dev/null || true

# 2. Apply to all existing local user accounts (UID >= 500)
for user in $(dscl . list /Users UniqueID | awk '$2 >= 500 && $1 != "nobody" && $1 !~ /^_/ {print $1}'); do
    user_home=$(dscl . -read "/Users/$user" NFSHomeDirectory 2>/dev/null | awk '{print $2}')
    if [ -n "$user_home" ]; then
        if ! sudo test -d "$user_home/Library/Preferences"; then
            sudo createhomedir -c -u "$user" >/dev/null 2>&1 || true
            sudo mkdir -p "$user_home/Library/Preferences"
            sudo chown -R "$user:staff" "$user_home/Library" 2>/dev/null || true
        fi
        echo "Enabling menu bar auto-hide for user: $user"
        sudo -H -u "$user" defaults write NSGlobalDomain _HIHideMenuBar -bool true
        sudo -H -u "$user" defaults write NSGlobalDomain AppleMenuBarVisibleInFullscreen -bool false
        sudo killall -u "$user" cfprefsd 2>/dev/null || true
    fi
done

# 3. Apply for the current user session (other users take effect on next login; a logout/reboot guarantees full refresh)
if [ -n "$SUDO_USER" ]; then
    sudo -u "$SUDO_USER" /System/Library/PrivateFrameworks/SystemAdministration.framework/Resources/activateSettings -u
    sudo -u "$SUDO_USER" killall ControlCenter SystemUIServer 2>/dev/null || true
else
    /System/Library/PrivateFrameworks/SystemAdministration.framework/Resources/activateSettings -u
    killall ControlCenter SystemUIServer 2>/dev/null || true
fi
