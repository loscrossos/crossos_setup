#!/bin/bash
# v1.0
# Make a directory accessible and writable to all logged-in Linux accounts (group:users),
# enforce setgid + inheritable POSIX default ACLs for newly created files/subfolders,
# and sanitize existing files & Git repos.
#
# Usage:
#   ./admin_share_folder.sh [directory]
#   (defaults to /shared)

set -euo pipefail

TARGET_DIR="${1:-/shared}"

# Normalize trailing slashes (except root "/")
if [ "$TARGET_DIR" != "/" ]; then
    TARGET_DIR="${TARGET_DIR%/}"
fi

# Safety guardrails: refuse system/root directories
case "$TARGET_DIR" in
    ""|"/"|"/usr"|"/bin"|"/sbin"|"/etc"|"/var"|"/lib"|"/lib64"|"/boot"|"/dev"|"/proc"|"/sys"|"/opt"|"/home"|"/root"|"/run")
        echo "Error: Refusing to recursively modify protected system directory: '$TARGET_DIR'" >&2
        exit 1
        ;;
esac

echo "Configuring & sanitizing shared writable folder on Linux: $TARGET_DIR"

# Ensure setfacl is available
if ! command -v setfacl >/dev/null 2>&1; then
    echo "Installing 'acl' package (provides setfacl)..."
    sudo env DEBIAN_FRONTEND=noninteractive apt-get update -qq
    sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y acl
fi

# Ensure 'users' group exists and all local human accounts (UID >= 1000, excluding nobody) belong to it
if ! getent group users >/dev/null 2>&1; then
    sudo groupadd users
fi
while IFS=: read -r uname _ uid _ _ _ _; do
    if [ "$uid" -ge 1000 ] && [ "$uid" -lt 65534 ] && [ "$uname" != "nobody" ]; then
        sudo usermod -aG users "$uname" 2>/dev/null || true
    fi
done < /etc/passwd

# Create directory if it does not exist yet
sudo mkdir -p "$TARGET_DIR"

# 1. Align group ownership, group-write bits, and setgid on all directories
sudo chgrp -R users "$TARGET_DIR"
sudo chmod -R g+rwX "$TARGET_DIR"
sudo find "$TARGET_DIR" -type d -exec sudo chmod g+s {} +

# 2. Apply live + default (inheritable) POSIX ACLs so new files/subfolders ignore umask and stay group-writable
sudo setfacl -R -m g:users:rwX "$TARGET_DIR"
sudo setfacl -R -d -m g:users:rwX "$TARGET_DIR"

# 3. Sanitize any Git repositories inside the shared folder to prevent dubious-ownership and object permission issues
if command -v git >/dev/null 2>&1; then
    SAFE_LIST="$(git config --system --get-all safe.directory 2>/dev/null || true)"
    while IFS= read -r gitdir; do
        [ -z "$gitdir" ] && continue
        repo_root="$(dirname "$gitdir")"
        echo "  Sanitizing Git repo for multi-user access: $repo_root"
        sudo git -C "$repo_root" config core.sharedRepository group 2>/dev/null || true
        if ! printf '%s\n' "$SAFE_LIST" | grep -Fxq "$repo_root" && ! printf '%s\n' "$SAFE_LIST" | grep -Fxq "*"; then
            sudo git config --system --add safe.directory "$repo_root" 2>/dev/null || true
            SAFE_LIST="${SAFE_LIST}"$'\n'"${repo_root}"
        fi
    done < <(find "$TARGET_DIR" -maxdepth 5 -type d -name ".git" 2>/dev/null || true)
fi

echo "Done! '$TARGET_DIR' and all existing/future contents are now accessible and writable by all local Linux users."
echo "Note: Accounts newly added to the 'users' group may need to log out and back in once for group membership to refresh."
