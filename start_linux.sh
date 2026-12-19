#!/bin/bash
# CrossOS Setup — Fresh-OS Bootstrapper & Launcher for Linux (Ubuntu / Kubuntu)
# Copy-paste on a fresh Linux system from an admin account:
#   bash -c "$(wget -qO- https://raw.githubusercontent.com/loscrossos/crossos_setup/main/start_linux.sh)"

set -euo pipefail

REPO_URL="https://github.com/loscrossos/crossos_setup"
TAR_URL="https://github.com/loscrossos/crossos_setup/archive/refs/heads/main.tar.gz"
TARGET_DIR="/shared/crossos_setup"

# If invoked directly from inside an existing clone, use that directory
SCRIPT_DIR=""
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi

if [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/crossos_app.py" ]; then
    APP_ROOT="$SCRIPT_DIR"
else
    echo "CrossOS Setup: Preparing repository in $TARGET_DIR..."
    sudo mkdir -p /shared
    sudo chmod a+rwx /shared

    if [ -d "$TARGET_DIR/.git" ] && command -v git >/dev/null 2>&1; then
        git -C "$TARGET_DIR" pull --ff-only || true
    elif [ ! -f "$TARGET_DIR/crossos_app.py" ]; then
        if command -v git >/dev/null 2>&1; then
            git clone "$REPO_URL" "$TARGET_DIR"
        else
            echo "CrossOS Setup: git not installed yet — downloading repository archive..."
            TMP_TAR="$(mktemp /tmp/crossos_setup.XXXXXX.tar.gz)"
            if command -v wget >/dev/null 2>&1; then
                wget -qO "$TMP_TAR" "$TAR_URL"
            elif command -v curl >/dev/null 2>&1; then
                curl -fsSL "$TAR_URL" -o "$TMP_TAR"
            else
                python3 -c "import urllib.request; urllib.request.urlretrieve('$TAR_URL', '$TMP_TAR')"
            fi
            mkdir -p "$TARGET_DIR"
            tar -xzf "$TMP_TAR" --strip-components=1 -C "$TARGET_DIR"
            rm -f "$TMP_TAR"
        fi
    fi
    APP_ROOT="$TARGET_DIR"
fi

if ! command -v python3 >/dev/null 2>&1; then
    echo "CrossOS Setup: Installing python3..."
    sudo apt-get update && sudo apt-get install -y python3
fi

echo "CrossOS Setup: Launching Control Center with administrator privileges..."
exec sudo --preserve-env=DISPLAY,WAYLAND_DISPLAY,XAUTHORITY,DBUS_SESSION_BUS_ADDRESS,XDG_CURRENT_DESKTOP,DESKTOP_SESSION,XDG_RUNTIME_DIR \
    python3 "$APP_ROOT/crossos_app.py" "$@"
