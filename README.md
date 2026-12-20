# CrossOS Setup — Your OS-Independent Productivity Toolkit

## Overview

Do you use Windows, macOS, or Linux — and dream of switching operating systems without losing your workflow?

What if you could configure your *current* system so that moving between Windows, Linux, and macOS feels effortless? If you are learning Python AI programming, don't learn *"the Windows way"* or *"the Linux way"* — learn **"the Python way"**! Whether you work in coding, graphic design, office productivity, video editing, or audio production, the best tools are already cross-platform.

OS migration? Dual-boot? Multi-boot? Got you covered — let's get **OS Independent (OSI)**!

That's exactly what this project aims to do:
- **Consistent cross-platform workflows**: Focus on free, open-source, industry-standard software available across Windows, Linux, and macOS.
- **Silent, unattended automation**: No tedious click-through wizards — run once from an admin account, grab a coffee, and come back to a machine configured the way you like it.
- **Clean multi-user architecture**: Install apps once system-wide from an admin account, then create debloated, privacy-hardened standard user accounts with per-user settings, avatars, wallpapers, scripts, and overrides.

---

## Quick Start: CrossOS Setup Control Center (Fresh OS — 1-Line Launch)

Paste the single line for your OS into a terminal on a **completely fresh system** (from an admin account). It automatically installs prerequisites if missing, clones/updates the repository, elevates cleanly, and opens the local browser-based **CrossOS Setup Control Center (v1.7.0)**:

- **Windows 11 (PowerShell):**
  ```powershell
  irm https://raw.githubusercontent.com/loscrossos/crossos_setup/main/start_win.ps1 | iex
  ```
- **Linux (Ubuntu / Kubuntu / Mint Terminal):**
  ```bash
  bash -c "$(wget -qO- https://raw.githubusercontent.com/loscrossos/crossos_setup/main/start_linux.sh)"
  ```
- **macOS (Terminal — run as admin user, do NOT prefix with `sudo`):**
  ```bash
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/loscrossos/crossos_setup/main/start_mac.sh)"
  ```

*(Prefer standalone CLI scripts? Every installer — `06x_install_dev_core_setup`, `07x_install_dev_ide`, `10x_install_commonapps`, and `admin_manage_user` — can still be run directly inside `win/`, `lin/`, or `mac/`. See the guides below.)*

---

## What the Control Center Does

The **CrossOS Setup Control Center** (`crossos_app.py`) runs directly on Python 3 using only the standard library (zero external dependencies) and guides you through three steps:

1. **Step 1 — Apps, OS Settings & System-Wide Tweaks**
   - **Auto-detection & smart presets**: Detects already-installed apps, OS version, GPU (NVIDIA CUDA / Apple Silicon), free disk space, and current OS tweak status across users. One-click presets: *Missing Recommended*, *AI / Python Dev*, *Day-to-Day Desktop*, or *Clear All*.
   - **Linux Snap-Free Migration**: Detects Snap packages and user data (`~/snap`), optionally backs up user data, installs native `.deb` Firefox first, purges `snapd`, and pins `/etc/apt/preferences.d/nosnap.pref` to block Snap from returning.
   - **Grouped App Suites**: *System & OS Settings*, *Base Developer Tools*, *Code Editors / IDEs*, and *Day-to-Day Tools* (14 common apps installed system-wide for all users).
   - **OS-Specific Tweaks & Shared Folder (System-Wide Defaults)**: Dark Mode, Set Firefox as Default Browser, Pin Terminal/CMD to Dock/Taskbar, Default Terminal/CMD Starting Folder, **Shared Writable Folder & Permission Sanitizer** (`/Users/Shared`, `/shared`, `C:\shared` — inheritable all-user write permissions + existing file & Git repo sanitization), Windows Explorer Tree View + File Suffixes + Win11 Classic Context Menu, Linux Windows-Style Alt+Tab + Dolphin/Nautilus Tree View, and macOS Windows-Style Scroll + Auto-Hide Menu Bar + Finder Expandable List View + Fast Keyboard Repeat.
   - **Per-App Dock / Taskbar Pinning**: Click `📌` on any supported app card to pin it to the Dock or Taskbar for all users.

2. **Step 2 — User Management, Privacy & Per-User Overrides**
   - **Instant User Creation**: Creates standard local accounts immediately with automatic **Windows debloating + first-login OOBE privacy skip** and **macOS Tahoe/Sequoia Setup Assistant skip** (Apple Account, Age Group, Liquid Glass, Touch ID, Siri, etc.) so new users land straight on the desktop, and automatically queues their default per-user developer setup (`user_dev_install`: **Claude Code**, **OpenCode**, **Antigravity CLI / `agy`**, IDE extensions, and `git-xet`).
   - **Compact Collapsible User Cards**: Cards start collapsed showing the user's circular picture/initials, role badge, and summary chips; click any card to expand or use **Expand All / Collapse All**.
   - **Full Account Controls**: Change Shown Name, Reset Password, Toggle **Admin ↔ Standard User**, Delete User, Visual **User Picture (Avatar)** & **Desktop Wallpaper** file picker with thumbnail preview, Per-User Setup Scripts, Per-OS **Privacy & First-Login Onboarding** controls (with 1-click *Disable All* & *Apply Now*), Per-User **Git Identity & Ed25519 SSH Key Inspector/Generator**, and Per-User **OS Tweak Overrides** (*Inherit / On / Off*).

3. **Step 3 — Review, Live Execution, Logs & Power Actions**
   - **Dry-Run Execution Plan**: Preview every step and shell command before executing.
   - **Live Output Console & Persistent Logs**: Real-time streaming output, search filter, sleep inhibition during long installs, 1-click **Retry Failed Only**, and automatic persistent logs saved to `logs/crossos_run_YYYYMMDD_HHMMSS.log` (browsable and downloadable at any time).
   - **Completion Banner & Post-Run Power Actions**: Prominent timer-based completion banner (confirmable from both top banner and sticky bottom bar) plus optional **Standby** or **Shut Down** after completion with a 30-second cancelable countdown.

4. **Maintenance & PC Migration**
   - **Export / Import Profile JSON (`v2`)**: Back up your entire PC setup (selected apps, pinned apps, terminal folder, system tweaks, user blueprints, avatars, wallpapers, Git identity, privacy options, and per-user overrides) to replicate your exact setup on a new computer. *Passwords and private SSH keys are never exported.*
   - **⚡ Upgrade Apps**: 1-click system-wide package upgrade (`winget upgrade --all`, `apt upgrade` snap-free, or `brew update && brew upgrade`).
   - **🖥 Desktop Icon & ⬆ Self-Update**: Create an Admin Desktop launcher in 1 click, and get notified automatically when a newer version is available on GitHub with 1-click self-update and restart.

---

## Vision

This project focuses on:
- **Learn-Once-Use-Forever**: What you learn should apply to any OS.
- **Cross-Platform Ecosystems**: Industry-standard tools that behave consistently across Windows, Linux, and macOS.
- **Open Source First**: Free open-source apps wherever possible; free proprietary tools only when essential.
- **Bloat-Free & Privacy-First Defaults**: Remove clutter and skip or disable invasive onboarding/telemetry prompts.
- **Optional GPU-Accelerated AI/Dev Setup**: Ready-to-go multi-version Python setup with CUDA (Windows/Linux) or Apple Metal (macOS).
- **Safe & Transparent**: No system hacks — only official OS mechanisms (`winget`, `apt`, `brew`, `reg`, `defaults`, `dconf`, `dscl`), with full command previews and logs.

---

## Supported Systems & Requirements

Your OS should be a currently supported release from its vendor. You can safely run CrossOS Setup on either a **completely fresh OS** or an **existing system** (already-installed tools are detected and skipped or updated).

| OS | System | Architecture | Status |
| --- | --- | --- | --- |
| **macOS** | **macOS Tahoe (26)** & **Sequoia (15)** | Apple Silicon (ARM64) | Tested (primary focus) |
| **macOS** | macOS Sonoma (14) / Ventura (13) | ARM64 / x64 | Supported |
| **Windows** | **Windows 11 Pro / Home** | x64 | Tested (primary focus) |
| **Linux** | **Kubuntu LTS 24.04 / 26.04** | x64 | Tested (primary focus) |
| **Linux** | Ubuntu LTS 24.04 / 26.04 | x64 | Tested |
| **Linux** | Linux Mint 22.x | x64 | Tested |

**Nomenclature:** OS-specific scripts are suffixed with **`w`** (Windows), **`l`** (Linux), or **`m`** (macOS). Features applying across all platforms are marked **CrossOS** or **OSI**.

---

## Documentation Guides

> **IMPORTANT:** Before making changes to an existing system with personal data, always create a backup of your important files.

| Step | Topic | Document |
| --- | --- | --- |
| **01** | Prerequisites, Package Managers, Fresh-OS Launch & Repo Clone | [01 — Enable CrossOS Setup](docs/01_enable_crossos_setup.md) |
| **02** | CrossOS Setup Control Center Complete Reference (UI, Tweaks, Privacy, Migration, Security) | [02 — Control Center Guide](docs/02_control_center_guide.md) |
| **06–07** | Python AI Development Environment & IDEs (CUDA / Metal / Python 3.8–3.14) | [06 — Development Environment Setup](docs/06_development_env_setup.md) |
| **10** | Day-to-Day Common Apps (14 Apps) & Local User Management Scripts | [10 — Common Apps & User Management](docs/10_common_apps_and_users.md) |

---

## Repository Structure

```text
crossos_setup/
├── start_win.ps1              # Windows 1-line fresh-OS bootstrapper & launcher
├── start_linux.sh             # Linux 1-line fresh-OS bootstrapper & launcher
├── start_mac.sh               # macOS 1-line fresh-OS bootstrapper & launcher
├── crossos_app.py             # Zero-dependency Python 3 Control Center server
├── app/                       # Browser UI (index.html, styles.css, app.js)
├── docs/                      # Detailed setup & reference documentation
├── win/                       # Windows standalone scripts & installers (.bat)
│   ├── 06w_install_dev_core_setup.bat
│   ├── 07w_install_dev_ide.bat
│   ├── 10w_install_commonapps.bat
│   ├── admin_manage_user.bat
│   ├── check06_dev_core_setup.bat
│   ├── user_dev_install.bat
│   └── installers/
├── lin/                       # Linux standalone scripts, installers & settings (.sh)
│   ├── 06l_install_dev_core_setup.sh
│   ├── 07l_install_dev_ide.sh
│   ├── 10l_install_commonapps.sh
│   ├── admin_manage_user.sh
│   ├── check06_dev_core_setup.sh
│   ├── user_dev_install.sh
│   ├── installers/
│   └── settings/
├── mac/                       # macOS standalone scripts, installers & settings (.sh)
│   ├── 00m_postos_install.sh
│   ├── 06m_install_dev_core_setup.sh
│   ├── 07m_install_dev_ide.sh
│   ├── 10m_install_commonapps.sh
│   ├── admin_manage_user.sh
│   ├── check06_dev_core_setup.sh
│   ├── user_dev_install.sh
│   ├── installers/
│   └── settings/
└── winuser_account_debloat.bat # Per-user Windows bloatware removal script
```

---

## Roadmap

- [x] Python AI Development Setup (Windows, Linux, macOS)
- [x] Day-to-Day Productivity Common Apps Suite (Windows, Linux, macOS)
- [x] Zero-Dependency Browser Control Center with Live Logs & Persistent Log History
- [x] Multi-User Account Management, Privacy Hardening & First-Login Wizard Bypass
- [x] PC Migration Blueprint Export / Import JSON & GitHub Self-Update
- [ ] Dual-Boot Setup Guide (Windows + Linux)
- [ ] Specialized Setups (Virtualization, Creative Studio, Self-Hosted Services)
