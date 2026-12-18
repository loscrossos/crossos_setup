#!/bin/bash
#V1.1
# Sets the computer suspend time to: 8 hours (in seconds and milliseconds)
#works on: Kubuntu LTS 24.04 (Plasma 5) & 26.04 (Plasma 6), Ubuntu LTS 24.04 & 26.04, Mint 22.1+
SUSPEND_SECONDS=28800
SUSPEND_MILLISECONDS=28800000

echo "Detecting desktop environment..."
DE=$(echo "$XDG_CURRENT_DESKTOP" | tr '[:upper:]' '[:lower:]')


if [[ "$DE" == *"kde"* ]]; then

    if command -v kwriteconfig6 >/dev/null 2>&1; then
        echo "KDE Plasma 6 detected. Applying settings using kwriteconfig6 (powerdevilrc)..."
        #set suspend time to 8 hours so we can leave the pc working over night if needed
        kwriteconfig6 --file powerdevilrc --group "AC" --group "SuspendAndShutdown" --key "AutoSuspendIdleTimeoutSec" $SUSPEND_SECONDS
        if command -v qdbus6 >/dev/null 2>&1; then
            qdbus6 org.kde.PowerDevil /org/kde/PowerDevil rereloadConfiguration >/dev/null 2>&1 || true
        fi
        echo "reading system settings"
        grep AutoSuspendIdleTimeoutSec ~/.config/powerdevilrc
    elif command -v kwriteconfig5 >/dev/null 2>&1; then
        echo "KDE Plasma 5 detected. Applying settings using kwriteconfig5 (powermanagementprofilesrc)..."
        #set suspend time to 8 hours so we can leave the pc working over night if needed
        kwriteconfig5 --file powermanagementprofilesrc --group "AC" --group "SuspendSession" --key "idleTime" $SUSPEND_MILLISECONDS
        # kwriteconfig5 --file powermanagementprofilesrc --group "Battery" --group "SuspendSession" --key "idleTime" $SUSPEND_MILLISECONDS
        # kwriteconfig5 --file powermanagementprofilesrc --group "LowBattery" --group "SuspendSession" --key "idleTime" $SUSPEND_MILLISECONDS
        echo "reading system settings"
        grep idleTime ~/.config/powermanagementprofilesrc
    else
        echo "KDE detected, but neither kwriteconfig6 nor kwriteconfig5 was found."
    fi

elif [[ "$DE" == *"gnome"* || "$DE" == *"cinnamon"* || "$DE" == *"unity"* ]]; then

    echo "GNOME-based environment detected. Applying settings using gsettings..."
    gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-timeout $SUSPEND_SECONDS
    gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 'suspend'
    echo "reading system settings"
    gsettings get org.gnome.settings-daemon.plugins.power sleep-inactive-ac-timeout
    gsettings get org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type


else
    echo "Unsupported or unknown desktop environment. You may need to set power settings manually: $XDG_CURRENT_DESKTOP"
fi
