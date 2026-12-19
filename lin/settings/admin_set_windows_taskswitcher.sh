#!/bin/bash
# Activate Windows-style Alt+Tab task switcher by default for ALL users (existing and newly created).
# Supports both GNOME (Ubuntu) and KDE Plasma 5/6 (Kubuntu).
# Run from an admin account (prompts for sudo when needed).

echo "CrossOS: Configuring Windows-style task switcher for all users..."

# --- 1. GNOME (Ubuntu): bind Alt+Tab to switch individual windows instead of grouped applications ---
if command -v dconf >/dev/null 2>&1 || [ -d /usr/share/gnome-shell ]; then
    sudo install -d -m 0755 /etc/dconf/profile /etc/dconf/db/local.d

    if [ ! -f /etc/dconf/profile/user ]; then
        sudo tee /etc/dconf/profile/user > /dev/null << 'EOF'
user-db:user
system-db:local
EOF
    elif ! grep -q '^system-db:local$' /etc/dconf/profile/user; then
        echo 'system-db:local' | sudo tee -a /etc/dconf/profile/user > /dev/null
    fi

    sudo tee /etc/dconf/db/local.d/00-windows-alt-tab > /dev/null << 'EOF'
[org/gnome/desktop/wm/keybindings]
switch-applications=['<Super>Tab']
switch-applications-backward=['<Shift><Super>Tab']
switch-windows=['<Alt>Tab']
switch-windows-backward=['<Shift><Alt>Tab']

[org/gnome/shell/window-switcher]
current-workspace-only=false
EOF

    if command -v dconf >/dev/null 2>&1; then
        sudo dconf update
    fi

    # Also apply immediately to current active GNOME session if running
    if command -v gsettings >/dev/null 2>&1 && [ -n "${DBUS_SESSION_BUS_ADDRESS:-}" ]; then
        TARGET_USER="${SUDO_USER:-$USER}"
        if [ "$TARGET_USER" != "root" ]; then
            sudo -u "$TARGET_USER" DBUS_SESSION_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS" \
                gsettings set org.gnome.desktop.wm.keybindings switch-applications "['<Super>Tab']" 2>/dev/null || true
            sudo -u "$TARGET_USER" DBUS_SESSION_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS" \
                gsettings set org.gnome.desktop.wm.keybindings switch-applications-backward "['<Shift><Super>Tab']" 2>/dev/null || true
            sudo -u "$TARGET_USER" DBUS_SESSION_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS" \
                gsettings set org.gnome.desktop.wm.keybindings switch-windows "['<Alt>Tab']" 2>/dev/null || true
            sudo -u "$TARGET_USER" DBUS_SESSION_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS" \
                gsettings set org.gnome.desktop.wm.keybindings switch-windows-backward "['<Shift><Alt>Tab']" 2>/dev/null || true
            sudo -u "$TARGET_USER" DBUS_SESSION_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS" \
                gsettings set org.gnome.shell.window-switcher current-workspace-only false 2>/dev/null || true
        fi
    fi
fi

# --- 2. KDE Plasma (Kubuntu): set KWin Alt+Tab Task Switcher to Windows-style Thumbnail Grid ---
KWRITECONFIG=""
if command -v kwriteconfig6 >/dev/null 2>&1; then
    KWRITECONFIG="kwriteconfig6"
elif command -v kwriteconfig5 >/dev/null 2>&1; then
    KWRITECONFIG="kwriteconfig5"
fi

if [ -n "$KWRITECONFIG" ]; then
    # System-wide default (/etc/xdg/kwinrc)
    sudo install -d -m 0755 /etc/xdg
    sudo "$KWRITECONFIG" --file /etc/xdg/kwinrc --group TabBox --key LayoutName "thumbnail_grid"

    # Skeleton default for newly created users (/etc/skel/.config/kwinrc)
    sudo install -d -m 0755 /etc/skel/.config
    sudo "$KWRITECONFIG" --file /etc/skel/.config/kwinrc --group TabBox --key LayoutName "thumbnail_grid"

    # Existing local users (UID >= 1000, excluding nobody)
    while IFS=: read -r username _ uid gid _ homedir _; do
        if [ "$uid" -ge 1000 ] && [ "$username" != "nobody" ] && [ -d "$homedir" ]; then
            sudo install -d -o "$uid" -g "$gid" -m 0755 "$homedir/.config"
            sudo -H -u "$username" "$KWRITECONFIG" --file "$homedir/.config/kwinrc" --group TabBox --key LayoutName "thumbnail_grid"
        fi
    done < /etc/passwd

    # Reconfigure KWin for current session if running
    if command -v qdbus6 >/dev/null 2>&1; then
        qdbus6 org.kde.KWin /KWin reconfigure 2>/dev/null || true
    elif command -v qdbus >/dev/null 2>&1; then
        qdbus org.kde.KWin /KWin reconfigure 2>/dev/null || true
    fi
fi

echo "CrossOS: Windows-style task switcher configured for all users."
