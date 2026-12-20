# 01 — Enable CrossOS Setup (Prerequisites & Bootstrap)

## Overview

This guide gets your fresh (or existing) Windows, Linux, or macOS system ready to run **CrossOS Setup** — either via the **1-Line Control Center Launcher** (recommended) or by **manually cloning the repository** for standalone CLI scripts.

What this prepares:
- Ensures your OS is up to date (prevents background update locks during installs).
- Enables the native package manager (`winget`, `apt`, or `Homebrew`) and Git.
- Sets up a shared folder accessible by both admin and standard user accounts (`/Users/Shared`, `C:\shared`, or `/shared`).
- Copies the `crossos_setup` repository onto your machine.

---

## Step 0: Update Your Operating System First

> **IMPORTANT:** Before running any installer, fully update your operating system and reboot if requested. Pending OS or driver updates frequently lock package managers (`apt`, `winget`, Windows Installer, Xcode CLI tools) and cause partial installs.

- **Windows:** Settings → *Windows Update* → install all pending updates and reboot.
- **macOS:** System Settings → *General → Software Update* → install updates and reboot.
- **Linux (Ubuntu / Kubuntu / Mint):**
  ```bash
  sudo apt -y update && sudo apt -y upgrade
  ```

---

## Option A: 1-Line Control Center Bootstrap (Recommended)

Run the single command for your OS from an **admin account**. It installs any missing bootstrap tools (Python 3 / Git / Homebrew on macOS), clones or updates `crossos_setup` into the shared directory, elevates appropriately, and launches the browser-based **CrossOS Setup Control Center**:

- **Windows 11 (PowerShell):**
  ```powershell
  irm https://raw.githubusercontent.com/loscrossos/crossos_setup/main/start_win.ps1 | iex
  ```
  - Auto-elevates via UAC, ensures Python 3 & Git via `winget`, clones into `C:\shared\crossos_setup`, and launches `crossos_app.py`.

- **Linux (Ubuntu / Kubuntu / Mint Terminal):**
  ```bash
  bash -c "$(wget -qO- https://raw.githubusercontent.com/loscrossos/crossos_setup/main/start_linux.sh)"
  ```
  - Creates `/shared`, ensures `python3` & `git` via `apt`, clones into `/shared/crossos_setup`, elevates via `sudo`, and opens the Control Center in your regular desktop browser.

- **macOS (Terminal — run as admin user, do NOT prefix with `sudo`):**
  ```bash
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/loscrossos/crossos_setup/main/start_mac.sh)"
  ```
  - Prompts once for your macOS admin password (securely passed to the Control Center via a `0700` temporary askpass file that is deleted immediately on read) so `.pkg` casks like TeamViewer and VeraCrypt/FUSE-T install completely unattended without hanging.
  - Runs `mac/00m_postos_install.sh` if Homebrew is missing, clones into `/Users/Shared/crossos_setup`, and launches `crossos_app.py`.

Once the Control Center opens, see [02 — Control Center Guide](02_control_center_guide.md) for a full walkthrough.

---

## Option B: Manual CLI Setup (TL;DR)

If you prefer running the standalone CLI scripts directly without the web Control Center:

**macOS** *(from an admin account — do not use `sudo` for Homebrew):*
```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/loscrossos/crossos_setup/HEAD/mac/00m_postos_install.sh)"
cd /Users/Shared
git clone https://github.com/loscrossos/crossos_setup
cd crossos_setup/mac
```

**Windows** *(from an Administrator Command Prompt / PowerShell):*
```bat
winget install Git.Git --silent --accept-package-agreements --accept-source-agreements --scope machine
mkdir C:\shared
cd C:\shared
git clone https://github.com/loscrossos/crossos_setup
cd crossos_setup\win
```

**Linux** *(from an admin account):*
```bash
sudo apt update && sudo apt install -y git
sudo mkdir -p /shared && sudo chmod a+rwx /shared
cd /shared
git clone https://github.com/loscrossos/crossos_setup
cd crossos_setup/lin
```

---

## Manual Step-by-Step Instructions

Prefer a video walkthrough of the manual setup? Watch: https://youtu.be/wdZRp-s3GRY

### 1. Install Package Manager & Git

- **macOS:**
  Run `00m_postos_install.sh` even if you already have Homebrew installed. It installs Xcode CLI tools, Homebrew, and Git silently (with `HOMEBREW_NO_ASK=1` and `NONINTERACTIVE=1` so Homebrew 6.0+/7.0+ never pauses for interactive confirmation) and configures `/opt/homebrew` permissions so non-admin standard accounts can use Homebrew software cleanly:
  ```bash
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/loscrossos/crossos_setup/HEAD/mac/00m_postos_install.sh)"
  ```

- **Windows:**
  Press the Windows key, type `cmd`, choose **Run as Administrator**, and install Git machine-wide via `winget`:
  ```bat
  winget install Git.Git --silent --accept-package-agreements --accept-source-agreements --scope machine
  ```

- **Linux:**
  Install Git via `apt` if not already present:
  ```bash
  sudo apt update && sudo apt install -y git
  ```

### 2. Create a Shared Directory Accessible by All Users

Keeping `crossos_setup` (and shared projects/repos) in a shared folder lets both your Admin account and your Standard User accounts read and write cleanly without permission conflicts:

| OS | Default Shared Path | Recommended Setup & Sanitizer Script (as Admin) |
| --- | --- | --- |
| **macOS** | `/Users/Shared` | `./mac/settings/admin_share_folder.sh` *(inheritable `staff` ACL + Git repo sanitization)* |
| **Windows** | `C:\shared` | `win\installers\admin_share_folder.bat` *(inheritable `BUILTIN\Users` NTFS Modify + Git repo sanitization)* |
| **Linux** | `/shared` | `sudo ./lin/settings/admin_share_folder.sh` *(`setgid` + inheritable POSIX default ACLs + Git repo sanitization)* |

*(You can also configure or re-sanitize any folder at any time in 1 click from Step 1 of the Control Center via **Shared Writable Folder & Permission Sanitizer**.)*

### 3. Clone the Repository & Enter Your OS Folder

```bash
# macOS: cd /Users/Shared
# Windows: cd C:\shared
# Linux: cd /shared
git clone https://github.com/loscrossos/crossos_setup
cd crossos_setup
```

Then enter your OS subfolder (`cd mac`, `cd win`, or `cd lin`), or launch the Control Center directly from the repo root with:
- **Windows (Admin):** `python crossos_app.py`
- **Linux:** `sudo python3 crossos_app.py`
- **macOS (Admin user, no sudo):** `python3 crossos_app.py`

---

## Next Steps

- [02 — Control Center Guide](02_control_center_guide.md)
- [06 — Python AI Development Environment Setup](06_development_env_setup.md)
- [10 — Common Apps & User Management](10_common_apps_and_users.md)
