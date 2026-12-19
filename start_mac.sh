#!/bin/bash
# CrossOS Setup — Fresh-OS Bootstrapper & Launcher for macOS
# Copy-paste on a fresh macOS system from an admin account (do NOT prefix with sudo):
#   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/loscrossos/crossos_setup/main/start_mac.sh)"

set -euo pipefail

if [ "$(id -u)" -eq 0 ]; then
    echo "Please run start_mac.sh as your normal macOS admin user (not with sudo) because Homebrew forbids root."
    exit 1
fi

REPO_URL="https://github.com/loscrossos/crossos_setup"
POSTOS_URL="https://raw.githubusercontent.com/loscrossos/crossos_setup/main/mac/00m_postos_install.sh"
TAR_URL="https://github.com/loscrossos/crossos_setup/archive/refs/heads/main.tar.gz"
TARGET_DIR="/Users/Shared/crossos_setup"

# Ensure Homebrew + Xcode Command Line Tools (git + python3) are installed on fresh macOS
if ! command -v /opt/homebrew/bin/brew >/dev/null 2>&1 && ! command -v /usr/local/bin/brew >/dev/null 2>&1 && ! command -v brew >/dev/null 2>&1; then
    echo "CrossOS Setup: Homebrew not detected — running silent macOS post-install bootstrap..."
    /bin/bash -c "$(curl -fsSL "$POSTOS_URL")"
fi

if [ -x /opt/homebrew/bin/brew ]; then
    eval "$(/opt/homebrew/bin/brew shellenv)"
elif [ -x /usr/local/bin/brew ]; then
    eval "$(/usr/local/bin/brew shellenv)"
fi

# Resolve repo directory
SCRIPT_DIR=""
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi

if [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/crossos_app.py" ]; then
    APP_ROOT="$SCRIPT_DIR"
else
    echo "CrossOS Setup: Preparing repository in $TARGET_DIR..."
    if [ -d "$TARGET_DIR/.git" ] && command -v git >/dev/null 2>&1; then
        git -C "$TARGET_DIR" pull --ff-only || true
    elif [ ! -f "$TARGET_DIR/crossos_app.py" ]; then
        if command -v git >/dev/null 2>&1; then
            git clone "$REPO_URL" "$TARGET_DIR"
        else
            TMP_TAR="$(mktemp /tmp/crossos_setup.XXXXXX.tar.gz)"
            curl -fsSL "$TAR_URL" -o "$TMP_TAR"
            mkdir -p "$TARGET_DIR"
            tar -xzf "$TMP_TAR" --strip-components=1 -C "$TARGET_DIR"
            rm -f "$TMP_TAR"
        fi
    fi
    APP_ROOT="$TARGET_DIR"
fi

# Authenticate once for silent sudo & Homebrew .pkg casks (TeamViewer, VeraCrypt/FUSE-T, etc.).
# Password is passed via a 0600 one-time temp file that crossos_app.py reads into RAM and deletes immediately.
ASKPASS_ARGS=()
if [ -t 0 ]; then
    echo "CrossOS Setup: Enter your macOS admin password once for fully unattended installs (TeamViewer, VeraCrypt/FUSE-T, system tweaks):"
    for _attempt in 1 2 3; do
        read -r -s -p "Admin password: " ADMIN_PASS
        echo ""
        if [ -z "$ADMIN_PASS" ]; then
            echo "Skipped — you can also unlock admin installs inside the web UI."
            break
        fi
        if printf '%s\n' "$ADMIN_PASS" | sudo -S -v 2>/dev/null; then
            TMP_DIR="$(umask 077 && mktemp -d /tmp/crossos_auth.XXXXXX)"
            PASS_FILE="$TMP_DIR/pass"
            umask 077
            printf '%s' "$ADMIN_PASS" > "$PASS_FILE"
            chmod 600 "$PASS_FILE"
            unset ADMIN_PASS
            ASKPASS_ARGS=(--mac-askpass-file "$PASS_FILE")
            echo "Admin authentication cached for unattended installs."
            break
        else
            echo "Incorrect password, please try again."
        fi
    done
    unset ADMIN_PASS
else
    sudo -v || true
fi

echo "CrossOS Setup: Launching Control Center..."
exec python3 "$APP_ROOT/crossos_app.py" "${ASKPASS_ARGS[@]}" "$@"
