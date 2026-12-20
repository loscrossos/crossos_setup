#!/bin/bash
# Pre-configure AltTab (Windows-like Alt+Tab switcher) for all macOS users (or a specific user).
# Eliminates manual first-launch setup: strips Gatekeeper quarantine, suppresses the first-launch
# settings wizard, sets clean defaults, installs LaunchAgent for auto-start at login, and starts AltTab.
#
# Usage:
#   admin_configure_alttab.sh                  # configure all local users (UID >= 501)
#   admin_configure_alttab.sh <username>       # configure one specific user
#   admin_configure_alttab.sh --disable        # disable auto-start for all local users

set -euo pipefail

DISABLE=0
TARGET_USER=""
if [ "${1:-}" = "--disable" ]; then
    DISABLE=1
elif [ -n "${1:-}" ]; then
    TARGET_USER="$1"
fi

APP_PATH="/Applications/AltTab.app"
BUNDLE_ID="com.lwouis.alt-tab-macos"

list_target_users() {
    if [ -n "$TARGET_USER" ]; then
        echo "$TARGET_USER"
    else
        dscl . list /Users UniqueID 2>/dev/null | awk '$2 >= 501 && $1 != "nobody" && $1 !~ /^_/ {print $1}'
    fi
}

if [ "$DISABLE" = "1" ]; then
    for user in $(list_target_users); do
        uhome=$(dscl . -read "/Users/$user" NFSHomeDirectory 2>/dev/null | awk '{print $2}')
        [ -z "$uhome" ] && uhome="/Users/$user"
        la="$uhome/Library/LaunchAgents/${BUNDLE_ID}.plist"
        if sudo test -f "$la"; then
            sudo rm -f "$la"
        fi
        sudo -H -u "$user" defaults write "$BUNDLE_ID" startAtLogin -string "false" 2>/dev/null || true
    done
    killall AltTab 2>/dev/null || true
    echo "Disabled AltTab auto-start for all users."
    exit 0
fi

if [ ! -d "$APP_PATH" ]; then
    echo "AltTab.app not found at $APP_PATH — skipping configuration."
    exit 0
fi

# Strip quarantine attribute so Gatekeeper never prompts on first launch
sudo xattr -dr com.apple.quarantine "$APP_PATH" 2>/dev/null || true

APP_VER=$(defaults read "$APP_PATH/Contents/Info" CFBundleShortVersionString 2>/dev/null || echo "11.10.2")
CONSOLE_USER=$(stat -f '%Su' /dev/console 2>/dev/null || true)

configure_user() {
    local user="$1"
    local uhome
    uhome=$(dscl . -read "/Users/$user" NFSHomeDirectory 2>/dev/null | awk '{print $2}')
    [ -z "$uhome" ] && uhome="/Users/$user"
    [ ! -d "$uhome" ] && return 0

    local uid
    uid=$(id -u "$user" 2>/dev/null || echo "")
    [ -z "$uid" ] && return 0

    sudo mkdir -p "$uhome/Library/Preferences" "$uhome/Library/LaunchAgents"

    # Write AltTab preferences with exact types expected by com.lwouis.alt-tab-macos
    local pref_plist="$uhome/Library/Preferences/${BUNDLE_ID}.plist"
    sudo python3 - "$pref_plist" "$APP_VER" <<'PYEOF'
import os, plistlib, sys

plist_path, app_ver = sys.argv[1], sys.argv[2]
data = {}
if os.path.isfile(plist_path):
    try:
        with open(plist_path, "rb") as f:
            data = plistlib.load(f)
    except Exception:
        data = {}

# AltTab stores its own preference flags/enums as strings; Sparkle/AppCenter use native bools
data["preferencesVersion"] = str(app_ver)
data["settingsWindowShownOnFirstLaunch"] = "true"
data["startAtLogin"] = "true"
data.setdefault("appearanceSize", "1")
data.setdefault("updatePolicy", "1")
data.setdefault("crashPolicy", "0")
data["SUHasLaunchedBefore"] = True
data["SUEnableAutomaticChecks"] = True
data["SUAutomaticallyUpdate"] = False
data["MSAppCenterNetworkRequestsAllowed"] = False

os.makedirs(os.path.dirname(plist_path), exist_ok=True)
with open(plist_path, "wb") as f:
    plistlib.dump(data, f, fmt=plistlib.FMT_BINARY)
PYEOF

    # Install AltTab's exact native LaunchAgent so it auto-starts at login for this user
    local la_plist="$uhome/Library/LaunchAgents/${BUNDLE_ID}.plist"
    sudo tee "$la_plist" > /dev/null <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>AssociatedBundleIdentifiers</key>
	<string>com.lwouis.alt-tab-macos</string>
	<key>Label</key>
	<string>com.lwouis.alt-tab-macos</string>
	<key>LegacyTimers</key>
	<true/>
	<key>LimitLoadToSessionType</key>
	<string>Aqua</string>
	<key>ProcessType</key>
	<string>Interactive</string>
	<key>Program</key>
	<string>/Applications/AltTab.app/Contents/MacOS/AltTab</string>
	<key>RunAtLoad</key>
	<true/>
</dict>
</plist>
EOF

    sudo chown "$user:staff" "$pref_plist" "$la_plist" 2>/dev/null || true
    sudo chmod 0600 "$pref_plist" 2>/dev/null || true
    sudo chmod 0644 "$la_plist" 2>/dev/null || true

    # Flush user preference cache so cfprefsd picks up the new plist immediately
    sudo -H -u "$user" defaults import "$BUNDLE_ID" "$pref_plist" 2>/dev/null || true
    sudo killall -u "$user" cfprefsd 2>/dev/null || true

    # Start AltTab immediately if this user currently owns the active macOS GUI session
    if [ "$user" = "$CONSOLE_USER" ]; then
        if ! pgrep -u "$user" -x "AltTab" >/dev/null 2>&1; then
            sudo launchctl asuser "$uid" sudo -H -u "$user" open -g -a "$APP_PATH" 2>/dev/null || \
                sudo -H -u "$user" open -g -a "$APP_PATH" 2>/dev/null || true
        fi
    fi

    echo "Pre-configured AltTab (v${APP_VER}, auto-start at login, first-launch wizard skipped) for '$user'."
}

for u in $(list_target_users); do
    configure_user "$u"
done

echo "AltTab pre-configuration complete. Note: if macOS prompts once for Accessibility / Screen Recording permission, toggle AltTab ON in System Settings -> Privacy & Security."
