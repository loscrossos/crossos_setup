#!/bin/bash
# Auto-hide KDE Plasma taskbar (supports Plasma 6 on Kubuntu 26.04 and Plasma 5 on Kubuntu 24.04)
if command -v qdbus6 >/dev/null 2>&1; then
    QDBUS="qdbus6"
else
    QDBUS="qdbus"
fi

"$QDBUS" org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript '
var panel = panels()[0];
panel.hiding = "autohide";
'