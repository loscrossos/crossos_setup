#!/bin/bash
# v1.0
# Make a directory accessible and writable to all logged-in macOS accounts (group:staff),
# enforce inheritable ACLs for newly created files/subfolders, and sanitize existing files & Git repos.
#
# Usage:
#   ./admin_share_folder.sh [directory]
#   (defaults to /Users/Shared)

set -euo pipefail

TARGET_DIR="${1:-/Users/Shared}"

# Normalize trailing slashes (except root "/")
if [ "$TARGET_DIR" != "/" ]; then
    TARGET_DIR="${TARGET_DIR%/}"
fi

# Safety guardrails: refuse system/root directories
case "$TARGET_DIR" in
    ""|"/"|"/System"|"/System/"*|"/usr"|"/bin"|"/sbin"|"/etc"|"/var"|"/private"|"/Applications"|"/Library"|"/Users"|"/Volumes"|"/dev")
        echo "Error: Refusing to recursively modify protected system directory: '$TARGET_DIR'" >&2
        exit 1
        ;;
esac

echo "Configuring & sanitizing shared writable folder on macOS: $TARGET_DIR"

# Create directory if it does not exist yet
sudo mkdir -p "$TARGET_DIR"

# 1. Remove stale/duplicate ACLs so re-running cleanly sanitizes permissions
sudo chmod -RN "$TARGET_DIR" 2>/dev/null || true

# 2. Align POSIX group & mode bits to staff (all local admin + standard accounts belong to staff)
sudo chgrp -R staff "$TARGET_DIR" 2>/dev/null || true
sudo chmod -R g+rwX "$TARGET_DIR" 2>/dev/null || true

# 3. Apply inheritable APFS/HFS+ ACL so existing AND all future files/subfolders stay writable by all local accounts
ACL_RULE="group:staff allow read,write,execute,delete,append,readattr,writeattr,readextattr,writeextattr,readsecurity,list,search,add_file,add_subdirectory,delete_child,file_inherit,directory_inherit"
sudo chmod -R +a "$ACL_RULE" "$TARGET_DIR"

# 4. Sanitize any Git repositories inside the shared folder to prevent dubious-ownership and object permission issues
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

echo "Done! '$TARGET_DIR' and all existing/future contents are now accessible and writable by all local macOS users."
