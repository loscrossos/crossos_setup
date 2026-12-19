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

    # Pre-mark macOS Setup Assistant (including macOS Tahoe Apple Account, Age Group, Liquid Glass,
    # Dark Mode, Touch ID, Siri, Privacy, Screen Time, Apple Intelligence) as completed so the user
    # lands directly on the Desktop without overwriting CrossOS preferences.
    OS_VER="$(sw_vers -productVersion 2>/dev/null || echo "26.0")"
    OS_BUILD="$(sw_vers -buildVersion 2>/dev/null || echo "25A000")"
    ADMIN_SA_PLIST="/Users/$CURRENT_ADMIN/Library/Preferences/com.apple.SetupAssistant.plist"
    USER_SA_PLIST="/Users/$USERNAME/Library/Preferences/com.apple.SetupAssistant.plist"
    USER_SA_MANAGED="/Users/$USERNAME/Library/Preferences/com.apple.SetupAssistant.managed.plist"

    sudo python3 - "$ADMIN_SA_PLIST" "$USER_SA_PLIST" "$USER_SA_MANAGED" "$OS_VER" "$OS_BUILD" << 'PYEOF'
import os, plistlib, re, sys

admin_plist, user_plist, user_managed, os_ver, os_build = sys.argv[1:6]
data = {}

# 1. Copy only non-PII completion/version keys from the already-configured admin account
#    (future-proof: captures macOS Tahoe / future release keys like Age Group & Liquid Glass automatically)
SAFE_KEY_RE = re.compile(r"^(DidSee|LastSeen|LastPrelogin|Skip|MiniBuddy|GestureMovieSeen|RunNonInteractive|PreviousSystem|PreviousBuild)")
if os.path.isfile(admin_plist):
    try:
        with open(admin_plist, "rb") as f:
            src = plistlib.load(f)
        for k, v in src.items():
            if SAFE_KEY_RE.match(k) and isinstance(v, (bool, int, str)):
                data[k] = v
    except Exception:
        pass

# 2. Explicitly enforce all known Setup Assistant & MiniBuddy skip flags (macOS 13 through 26 Tahoe)
bool_true_keys = [
    "DidSeeCloudSetup",
    "DidSeeAppleAccountSetup",
    "DidSeeAppleIDSetup",
    "DidSeeSiriSetup",
    "DidSeePrivacy",
    "DidSeeAppearanceSetup",
    "DidSeeLiquidGlassSetup",
    "DidSeeStyleSetup",
    "DidSeeAgeGroupSetup",
    "DidSeeAgeAssuranceSetup",
    "DidSeeTouchIDSetup",
    "DidSeeScreenTime",
    "DidSeeApplePaySetup",
    "DidSeeActivationLock",
    "DidSeeTrueTonePrivacy",
    "DidSeeiCloudLoginForStorageServices",
    "DidSeeSyncSetup",
    "DidSeeSyncSetup2",
    "DidSeeAvatarSetup",
    "DidSeeAccessibility",
    "DidSeeIntelligence",
    "DidSeeUnlockWithWatch",
    "DidSeeTermsOfAddress",
    "DidSeeSetupComplete",
    "DidSeeWallpaperSetup",
    "SkipCloudSetup",
    "SkipFirstLoginOptimization",
    "RunNonInteractive",
    "MiniBuddyLaunchedPostMigration",
]
for k in bool_true_keys:
    data[k] = True

data["MiniBuddyShouldLaunchToResumeSetup"] = False
data["GestureMovieSeen"] = "none"
data["LastSeenCloudProductVersion"] = os_ver
data["LastSeenSiriProductVersion"] = os_ver
data["LastSeenIntelligenceProductVersion"] = os_ver
data["LastSeenBuddyBuildVersion"] = os_build
data["LastPreloginTasksPerformedVersion"] = os_ver
data["LastPreloginTasksPerformedBuild"] = os_build
data["PreviousSystemVersion"] = os_ver
data["PreviousBuildVersion"] = os_build

os.makedirs(os.path.dirname(user_plist), exist_ok=True)
with open(user_plist, "wb") as f:
    plistlib.dump(data, f, fmt=plistlib.FMT_BINARY)

# 3. Also write managed SkipSetupItems list (covers macOS Tahoe AppleID, LiquidGlass, AgeAssurance, etc.)
managed = {
    "SkipCloudSetup": True,
    "SkipSiriSetup": True,
    "SkipPrivacySetup": True,
    "SkipAppearance": True,
    "SkipTouchIDSetup": True,
    "SkipScreenTime": True,
    "SkipiCloudStorageSetup": True,
    "SkipSetupItems": [
        "Welcome",
        "AppleID",
        "AppleAccount",
        "AgeAssurance",
        "AgeGroup",
        "LiquidGlass",
        "Appearance",
        "Analytics",
        "Privacy",
        "ScreenTime",
        "Siri",
        "Intelligence",
        "TouchID",
        "FileVault",
        "TermsOfAddress",
        "Accessibility",
        "Wallpaper",
        "UpdateCompleted",
    ],
}
with open(user_managed, "wb") as f:
    plistlib.dump(managed, f, fmt=plistlib.FMT_BINARY)
PYEOF

    sudo defaults write "/Users/$USERNAME/Library/Preferences/com.apple.touristd.plist" seed-https://help.apple.com/osx/mac/10.12/whats-new -date "$(date -u +%Y-%m-%dT%H:%M:%SZ)" 2>/dev/null || true
    sudo chown -R "$USERNAME:staff" "/Users/$USERNAME/Library"
    sudo killall -u "$USERNAME" cfprefsd 2>/dev/null || true

    echo "User '$USERNAME' created successfully (standard non-admin account, macOS Setup Assistant skipped)."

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
