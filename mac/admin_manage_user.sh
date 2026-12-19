#!/bin/bash
# v1.0
# Create or delete a standard (non-admin) local user account on macOS.
# Run from an admin account (prompts for sudo when needed).
#
# Usage:
#   ./admin_manage_user.sh create <username> <password>
#   ./admin_manage_user.sh delete <username>
#   ./admin_manage_user.sh   (interactive mode)

set -euo pipefail

usage() {
    echo "Usage:"
    echo "  $0 create <username> [password]"
    echo "  $0 delete <username>"
    echo "  $0  (interactive prompt)"
}

ACTION="${1:-}"
USERNAME="${2:-}"
PASSWORD="${3:-}"

if [ -z "$ACTION" ]; then
    echo "CrossOS macOS User Management"
    read -r -p "Action (create/delete): " ACTION
fi

ACTION="$(printf '%s' "$ACTION" | tr '[:upper:]' '[:lower:]')"
if [ "$ACTION" != "create" ] && [ "$ACTION" != "delete" ]; then
    echo "Error: Invalid action '$ACTION'. Use 'create' or 'delete'." >&2
    usage >&2
    exit 1
fi

if [ -z "$USERNAME" ]; then
    read -r -p "Username: " USERNAME
fi

if [[ ! "$USERNAME" =~ ^[a-z_][a-z0-9_-]{0,31}$ ]]; then
    echo "Error: Invalid username '$USERNAME'. Use lowercase letters, digits, '_' or '-' starting with a letter or '_'." >&2
    exit 1
fi

CURRENT_ADMIN="${SUDO_USER:-$USER}"

if [ "$ACTION" = "create" ]; then
    if id "$USERNAME" >/dev/null 2>&1; then
        echo "Error: User '$USERNAME' already exists." >&2
        exit 1
    fi

    if [ -z "$PASSWORD" ]; then
        read -r -s -p "Password for '$USERNAME': " PASSWORD
        echo ""
        read -r -s -p "Confirm password: " PASSWORD_CONFIRM
        echo ""
        if [ "$PASSWORD" != "$PASSWORD_CONFIRM" ]; then
            echo "Error: Passwords do not match." >&2
            exit 1
        fi
    fi

    if [ -z "$PASSWORD" ]; then
        echo "Error: Password cannot be empty." >&2
        exit 1
    fi

    echo "Creating standard macOS user '$USERNAME'..."
    # Omitting -admin creates a standard non-admin account with home directory /Users/$USERNAME
    sudo sysadminctl -addUser "$USERNAME" -fullName "$USERNAME" -password "$PASSWORD" -home "/Users/$USERNAME"

    # Populate full home folder skeleton immediately so per-user preferences can be applied before first login
    sudo createhomedir -c -u "$USERNAME" >/dev/null 2>&1 || true
    sudo mkdir -p "/Users/$USERNAME/Library/Preferences"

    # Pre-mark macOS Setup Assistant (Dark Mode, Touch ID, Siri, Apple ID, Privacy, Screen Time, Apple Intelligence)
    # as completed so the user lands directly on the Desktop without overwriting CrossOS preferences
    OS_VER="$(sw_vers -productVersion 2>/dev/null || echo "15.0")"
    OS_BUILD="$(sw_vers -buildVersion 2>/dev/null || echo "24A000")"
    SA_PLIST="/Users/$USERNAME/Library/Preferences/com.apple.SetupAssistant.plist"
    for KEY in \
        DidSeeCloudSetup \
        DidSeeSiriSetup \
        DidSeePrivacy \
        DidSeeAppearanceSetup \
        DidSeeTouchIDSetup \
        DidSeeScreenTime \
        DidSeeApplePaySetup \
        DidSeeActivationLock \
        DidSeeTrueTonePrivacy \
        DidSeeiCloudLoginForStorageServices \
        DidSeeSyncSetup \
        DidSeeSyncSetup2 \
        DidSeeAvatarSetup \
        DidSeeAccessibility \
        DidSeeIntelligence \
        DidSeeUnlockWithWatch \
        DidSeeTermsOfAddress \
        DidSeeSetupComplete \
        SkipFirstLoginOptimization \
        RunNonInteractive; do
        sudo defaults write "$SA_PLIST" "$KEY" -bool true
    done
    sudo defaults write "$SA_PLIST" GestureMovieSeen -string "none"
    sudo defaults write "$SA_PLIST" LastSeenCloudProductVersion -string "$OS_VER"
    sudo defaults write "$SA_PLIST" LastSeenBuddyBuildVersion -string "$OS_BUILD"
    sudo defaults write "$SA_PLIST" LastPreloginTasksPerformedVersion -string "$OS_VER"
    sudo defaults write "$SA_PLIST" LastPreloginTasksPerformedBuild -string "$OS_BUILD"
    sudo defaults write "/Users/$USERNAME/Library/Preferences/com.apple.touristd.plist" seed-https://help.apple.com/osx/mac/10.12/whats-new -date "$(date -u +%Y-%m-%dT%H:%M:%SZ)" 2>/dev/null || true
    sudo chown -R "$USERNAME:staff" "/Users/$USERNAME/Library"

    echo "User '$USERNAME' created successfully (standard non-admin account, first-login Setup Assistant skipped)."

elif [ "$ACTION" = "delete" ]; then
    if ! id "$USERNAME" >/dev/null 2>&1; then
        echo "Error: User '$USERNAME' does not exist." >&2
        exit 1
    fi

    TARGET_UID="$(id -u "$USERNAME")"
    if [ "$USERNAME" = "root" ] || [ "$USERNAME" = "nobody" ] || [ "$USERNAME" = "Shared" ] || [ "$USERNAME" = "$CURRENT_ADMIN" ] || [ "$TARGET_UID" -lt 501 ]; then
        echo "Error: Refusing to delete protected or current admin account '$USERNAME' (UID $TARGET_UID)." >&2
        exit 1
    fi

    echo "Deleting macOS user '$USERNAME' and removing home directory..."
    sudo sysadminctl -deleteUser "$USERNAME"
    if [ -d "/Users/$USERNAME" ]; then
        sudo rm -rf "/Users/$USERNAME"
    fi

    echo "User '$USERNAME' deleted successfully."
fi
