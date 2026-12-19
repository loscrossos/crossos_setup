#!/bin/bash
# Set mouse scroll direction to Windows style (disable macOS "Natural" scrolling) globally for all users.
# Run as an admin user (the script will prompt for sudo when needed).

# 1. Set system-wide default (applies to newly created users and users without a per-user override)
sudo defaults write /Library/Preferences/.GlobalPreferences com.apple.swipescrolldirection -bool false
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
        echo "Setting Windows-style scroll direction for user: $user"
        sudo -H -u "$user" defaults write NSGlobalDomain com.apple.swipescrolldirection -bool false
        sudo killall -u "$user" cfprefsd 2>/dev/null || true
    fi
done

# 3. Apply immediately for the current user session (other users take effect on next login)
if [ -n "$SUDO_USER" ]; then
    sudo -u "$SUDO_USER" /System/Library/PrivateFrameworks/SystemAdministration.framework/Resources/activateSettings -u
else
    /System/Library/PrivateFrameworks/SystemAdministration.framework/Resources/activateSettings -u
fi
