#!/bin/bash
if command -v kwriteconfig6 >/dev/null 2>&1; then
    KWRITECONFIG="kwriteconfig6"
else
    KWRITECONFIG="kwriteconfig5"
fi

"$KWRITECONFIG" --file kwinrc --group TabBox --key LayoutName "thumbnail_grid"


# Alternative styles:
#kwriteconfig6 --file kwinrc --group TabBox --key LayoutName "thumbnails"  # Compact thumbnails
#kwriteconfig6 --file kwinrc --group TabBox --key LayoutName "icons"       # Icon-only
#kwriteconfig6 --file kwinrc --group TabBox --key LayoutName "coverflow"   # 3D cover flow


# Reconfigure KWin safely (works on both Wayland in Kubuntu 26.04 and X11)
if command -v qdbus6 >/dev/null 2>&1; then
    qdbus6 org.kde.KWin /KWin reconfigure
elif command -v qdbus >/dev/null 2>&1; then
    qdbus org.kde.KWin /KWin reconfigure
elif [ "$XDG_SESSION_TYPE" != "wayland" ]; then
    kwin_x11 --replace &>/dev/null &
fi
