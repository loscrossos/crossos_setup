#!/bin/bash
# CrossOS Setup — Fresh-OS Bootstrapper & Launcher for Linux (Ubuntu / Kubuntu)
# Copy-paste on a fresh Linux system from an admin account:
#   bash -c "$(wget -qO- https://raw.githubusercontent.com/loscrossos/crossos_setup/main/start_linux.sh)"

set -euo pipefail

REPO_URL="https://github.com/loscrossos/crossos_setup"
TAR_URL="https://github.com/loscrossos/crossos_setup/archive/refs/heads/main.tar.gz"
TARGET_DIR="/shared/crossos_setup"

# Detect headless/CLI mode (--no-browser, --cli, or CROSSOS_CLI_AUTH=1)
CLI_AUTH_MODE=0
if [ "${CROSSOS_CLI_AUTH:-0}" = "1" ]; then
    CLI_AUTH_MODE=1
fi
for arg in "$@"; do
    case "$arg" in
        --no-browser|--cli) CLI_AUTH_MODE=1 ;;
    esac
done

# If invoked directly from inside an existing clone, use that directory
SCRIPT_DIR=""
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi

if [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/crossos_app.py" ]; then
    APP_ROOT="$SCRIPT_DIR"
else
    # In GUI mode as non-root, prefer /shared if writable (or already cloned), else clone to ~/.local/share/crossos_setup
    # so we avoid prompting for sudo in the terminal before the Web UI opens.
    if [ "$(id -u)" -eq 0 ] || [ "$CLI_AUTH_MODE" -eq 1 ]; then
        echo "CrossOS Setup: Preparing repository in $TARGET_DIR..."
        sudo mkdir -p /shared
        sudo chmod a+rwx /shared
    elif [ -d "$TARGET_DIR" ] && [ -w "$TARGET_DIR" ]; then
        echo "CrossOS Setup: Using existing repository in $TARGET_DIR..."
    elif [ -d /shared ] && [ -w /shared ]; then
        echo "CrossOS Setup: Preparing repository in $TARGET_DIR..."
    else
        TARGET_DIR="$HOME/.local/share/crossos_setup"
        mkdir -p "$(dirname "$TARGET_DIR")"
        echo "CrossOS Setup: Preparing repository in $TARGET_DIR..."
    fi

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

# In GUI mode (default, non-root, with desktop session), launch unprivileged so the browser opens immediately
# and you enter your admin password ONCE in the Web UI (same feel as macOS & Windows).
# In headless/CLI mode (--cli / --no-browser / no DISPLAY/WAYLAND_DISPLAY), prompt once via sudo in the terminal.
if [ "$(id -u)" -eq 0 ]; then
    echo "CrossOS Setup: Launching Control Center..."
    exec python3 "$APP_ROOT/crossos_app.py" "$@"
elif [ "$CLI_AUTH_MODE" -eq 1 ] || { [ -z "${DISPLAY:-}" ] && [ -z "${WAYLAND_DISPLAY:-}" ]; }; then
    echo "CrossOS Setup (CLI/Headless): Launching Control Center with administrator privileges..."
    exec sudo --preserve-env=DISPLAY,WAYLAND_DISPLAY,XAUTHORITY,DBUS_SESSION_BUS_ADDRESS,XDG_CURRENT_DESKTOP,DESKTOP_SESSION,XDG_RUNTIME_DIR \
        python3 "$APP_ROOT/crossos_app.py" "$@"
else
    echo "CrossOS Setup: Launching Control Center (enter your admin password once in the Web UI)..."
    exec python3 "$APP_ROOT/crossos_app.py" "$@"
fi
