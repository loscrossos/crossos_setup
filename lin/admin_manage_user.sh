#!/bin/bash
# v1.0
# Create or delete a standard (non-admin) local user account on Linux.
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
    echo "CrossOS Linux User Management"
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

    echo "Creating standard user '$USERNAME'..."
    sudo useradd -m -s /bin/bash "$USERNAME"
    printf '%s:%s\n' "$USERNAME" "$PASSWORD" | sudo chpasswd

    # Add to standard desktop media/device groups if present (never sudo/admin)
    for grp in audio video plugdev users; do
        if getent group "$grp" >/dev/null 2>&1; then
            sudo usermod -aG "$grp" "$USERNAME"
        fi
    done

    echo "User '$USERNAME' created successfully (standard non-admin account)."

elif [ "$ACTION" = "delete" ]; then
    if ! id "$USERNAME" >/dev/null 2>&1; then
        echo "Error: User '$USERNAME' does not exist." >&2
        exit 1
    fi

    TARGET_UID="$(id -u "$USERNAME")"
    if [ "$USERNAME" = "root" ] || [ "$USERNAME" = "nobody" ] || [ "$USERNAME" = "$CURRENT_ADMIN" ] || [ "$TARGET_UID" -lt 1000 ]; then
        echo "Error: Refusing to delete protected or current admin account '$USERNAME' (UID $TARGET_UID)." >&2
        exit 1
    fi

    echo "Deleting user '$USERNAME' and removing home directory..."
    sudo loginctl terminate-user "$USERNAME" 2>/dev/null || true
    sudo pkill -KILL -u "$USERNAME" 2>/dev/null || true
    sleep 1
    sudo userdel -r "$USERNAME"

    echo "User '$USERNAME' deleted successfully."
fi
