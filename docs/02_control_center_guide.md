# 02 — CrossOS Setup Control Center Guide

The **CrossOS Setup Control Center** (`crossos_app.py` + `app/`) is a local, zero-dependency web application built strictly on the Python 3 standard library and vanilla HTML/CSS/JS. It detects your operating system, scans what is already installed, manages OS tweaks and local users, executes setup jobs with live streaming output, saves persistent run logs, and exports/imports complete PC migration blueprints.

---

## Launching the Control Center

### Fresh OS (1-Line Bootstrap)
- **Windows (PowerShell):** `irm https://raw.githubusercontent.com/loscrossos/crossos_setup/main/start_win.ps1 | iex`
- **Linux (Terminal):** `bash -c "$(wget -qO- https://raw.githubusercontent.com/loscrossos/crossos_setup/main/start_linux.sh)"`
- **macOS (Admin Terminal, no `sudo`):** `/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/loscrossos/crossos_setup/main/start_mac.sh)"`

### From an Already-Cloned Repository
```bash
# Windows (Administrator terminal)
python crossos_app.py

# Linux (root/sudo)
sudo python3 crossos_app.py

# macOS (Admin user — Homebrew forbids running as root)
python3 crossos_app.py
```

### Optional CLI Arguments
| Flag | Description |
| --- | --- |
| `--port <N>` | Bind to a specific localhost port (default: random free ephemeral port on `127.0.0.1`). |
| `--token <STR>` | Use a custom session token (default: 24-byte CSPRNG URL-safe token). |
| `--no-browser` | Start the server without automatically opening a browser window. |
| `--macos-askpass-file <PATH>` | macOS only: load cached admin password from a `0700` file (used by `start_mac.sh`; deleted immediately after reading). |

---

## Top Bar Controls

| Control | Purpose |
| --- | --- |
| **⚡ Upgrade Apps** | Runs a 1-click system-wide upgrade (`winget upgrade --all` on Windows, snap-free `apt-get update && upgrade` on Linux, `brew update` + `brew upgrade` on macOS) with live logs and completion banner. |
| **🖥 Desktop Icon** | *(Admin mode)* Creates an OS-native launcher shortcut on the Administrator Desktop (`CrossOS Setup.lnk`, `crossos-setup.desktop`, or `CrossOS Setup.command`). |
| **⬆ Check Update / Update** | Compares local HEAD against GitHub `main`. Glows green when a newer commit is detected; clicking pulls the latest release and seamlessly restarts the Control Center on the same port and token. |
| **📋 Logs** | Jumps directly to the **Saved Run Logs** viewer in Step 3. |
| **Export / Import JSON** | Saves or restores a full PC migration blueprint (`crossos_profile_version: 2`). |
| **↻ Re-Scan** | Re-detects installed packages, Snap state, OS tweaks across users, and local accounts. |
| **🌓 Theme Toggle** | Switches the Control Center UI between Dark and Light mode. |

---

## Step 1 — Apps, OS Settings & System-Wide Tweaks

### Smart Presets
- **Missing Recommended** *(default)*: Selects recommended system settings, dev tools, IDEs, and day-to-day apps that are not yet installed. Only auto-enables *Apply system-wide tweaks* when at least one recommended tweak is currently unset.
- **AI / Python Dev**: Selects the full GPU-accelerated Python AI stack (compilers, CUDA/Metal, Python versions, Git/LFS/Xet, FFmpeg, eSpeak-NG, VS Code, VSCodium, plus common tools).
- **Day-to-Day Desktop**: Selects system settings and everyday productivity apps without heavy developer toolchains.
- **Clear All**: Deselects everything so you can pick individual items manually.

### Linux Snap-Free Migration Card *(Linux only)*
When `snapd` is detected on Ubuntu/Kubuntu:
- Lists all installed Snap packages and detects any user data stored in `/home/*/snap` or `/root/snap`.
- Offers checkboxes to **install native `.deb` Firefox first** (via Mozilla's official APT repo), **back up `~/snap` user data** to `/shared/snap_backup_<timestamp>` (or `/var/backups`), purge all snaps and `snapd`, and pin `/etc/apt/preferences.d/nosnap.pref` (`Pin-Priority: -10`) so `apt` never reinstalls Snap behind your back.

### OS-Specific Tweaks (System-Wide Defaults)
Every tweak shows its live detected status (**`Currently: On`**, **`Currently: Off`**, or amber **`Currently: Missing for: <user>`** on multi-user systems). Tweaks marked **Overridable** can be individually set to **Inherit / On / Off** per user in Step 2.

| Tweak | Windows | Linux | macOS | Per-User Override |
| --- | :---: | :---: | :---: | :---: |
| **Dark Mode by Default** | `AppsUseLightTheme=0`, `SystemUsesLightTheme=0` | GNOME `prefer-dark` / KDE `BreezeDark` | `AppleInterfaceStyle=Dark` | Yes |
| **Set Firefox as Default Browser** | `firefox.exe -setDefaultBrowser` | `update-alternatives` + `xdg-settings` | `open -a Firefox --args --make-default-browser` | No |
| **Pin Terminal / CMD to Dock / Taskbar** | Windows Terminal & CMD (`LayoutModification.xml`) | Konsole / GNOME Terminal / Console | `/System/Applications/Utilities/Terminal.app` | Yes |
| **Explorer Tree View Always On & Follows Open Folder** | `NavPaneShowAllFolders=1`, `PageSpaceControlSizer`, `NavPaneExpandToCurrentFolder=1` | — | — | Yes |
| **Show File Extensions & Hidden Files** | `HideFileExt=0`, `Hidden=1` | — | — | Yes |
| **Windows 11 Classic Full Right-Click Menu & No Start Ads** | CLSID `{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}` + Start ads off | — | — | Yes |
| **Windows-Style Alt+Tab Task Switcher** | Native | GNOME `switch-windows` / KDE `thumbnail_grid` | *(AltTab app in System Settings)* | Yes |
| **File Manager Tree View Following Open Folder** | *(Explorer tweaks above)* | KDE Dolphin Folders panel + Expandable Details / GNOME Nautilus tree list | — | Yes |
| **KDE Plasma Auto-Hide Taskbar** | — | KDE Plasma panel auto-hide | — | Yes |
| **Windows-Style Mouse Scroll Direction** | Native | Native | `com.apple.swipescrolldirection=false` (global `0644` + per-user) | Yes |
| **Auto-Hide Top Menu Bar** | — | — | `_HIHideMenuBar=true`, `AppleMenuBarVisibleInFullscreen=false` | Yes |
| **Finder Expandable List View, Path Bar & Extensions** | — | — | Expandable List (`Nlsv` `▶` arrows), `_FXSortFoldersFirst`, Path Bar, Status Bar, Sidebar, File Extensions *(macOS Finder has no left-pane folder tree)* | Yes |
| **Fast Key Repeat & Disable Smart Quotes / Dashes** | — | — | `KeyRepeat=2`, `InitialKeyRepeat=15`, `ApplePressAndHoldEnabled=false`, smart quotes/dashes off | Yes |

### Developer Environment Tweaks
- **Default Terminal / CMD Starting Folder**: Enter any directory (e.g., `C:\dev` on Windows, `~/dev` on macOS/Linux) so new interactive terminal windows open directly in your workspace folder:
  - **Windows**: Updates Windows Terminal `settings.json`, `Command Prompt.lnk` working directory, and interactive PowerShell `$PROFILE` *(never touches `Command Processor\AutoRun` so scripts are never broken)*.
  - **Linux / macOS**: Adds a clean guarded interactive-only block to `.bashrc` / `.zshrc` (and `/etc/skel/.bashrc` on Linux).
- **Shared Writable Folder & Permission Sanitizer**: Makes any chosen directory (defaults to `/Users/Shared` on macOS, `/shared` on Linux, `C:\shared` on Windows) accessible and writable by every logged-in local account with **inheritable permissions** so newly created files & subfolders keep that access, and **sanitizes** all existing files, subfolders, and Git repositories (`core.sharedRepository group` + system `safe.directory`) inside. Run it immediately via **Sanitize & Apply Now**, queue it in Step 3, or invoke the standalone CLI script (`mac/settings/admin_share_folder.sh`, `lin/settings/admin_share_folder.sh`, or `win/installers/admin_share_folder.bat`).

### Per-App Dock / Taskbar Pinning
Every supported app card displays a **`📌 Pin`** button. Toggling it schedules pinning that app to the Dock (macOS) or Taskbar/Panel (Windows & Linux) after installation completes.

---

## Step 2 — User Management, Privacy & Per-User Overrides

### Creating a New Standard User (`+ Create User Now`)
Clicking **`+ Create User Now`** creates the local OS account **immediately** so its card appears below for configuration (per-user tasks, picture, wallpaper, Git identity, privacy options, and tweak overrides then run in Step 3):
- **Windows**: Removes provisioned bloatware, configures `Default\NTUSER.DAT` for first-login debloating (`winuser_account_debloat.bat`), skips the first-login OOBE privacy wizard (`DisablePrivacyExperience=1`), and hardens privacy defaults automatically.
- **macOS (Sequoia & Tahoe 26)**: Runs `sysadminctl -addUser` + `createhomedir -c -u`, clones only non-PII `DidSee*` / `LastSeen*` / `MiniBuddy*` keys from the admin's `com.apple.SetupAssistant.plist`, and writes `com.apple.SetupAssistant.managed.plist` (`SkipSetupItems` incl. `AppleID`, `AgeGroup`, `AgeAssurance`, `LiquidGlass`, `Siri`, `TouchID`, `ScreenTime`, `Intelligence`) so first login lands directly on the desktop.
- **Linux**: Creates a standard non-admin account with `/bin/bash` and home directory.

### Collapsible User Cards
All user cards start **collapsed by default** to keep the interface clean, displaying the user's circular avatar/initial, shown name (`@username`), role badge (`Admin` / `Standard User`), and a live summary chip (e.g., `1 script · 5 privacy · Picture · Wallpaper`). Click any card header to expand it, or click **Expand All / Collapse All**.

Inside an expanded user card:
- **Account Actions**:
  - **Name**: Change the user's display/shown name immediately.
  - **Password**: Reset/change the account password immediately.
  - **Make Admin / Make Standard**: Promote or demote account privileges (the currently active admin and system accounts are protected).
  - **Delete**: Permanently deletes a non-protected user and their home/profile directory (with confirmation).
- **User Picture (Avatar)**: Visual image picker (`Browse…` with OS quick roots like `/Library/User Pictures`, `Account Pictures`, `/usr/share/pixmaps`), circular preview, and immediate **Apply** button (`sips` + `dsimport` `JPEGPhoto` on macOS, AccountsService + `~/.face` on Linux, `AccountPicture\Users\<SID>` on Windows).
- **Desktop Wallpaper**: Visual image picker (`Browse…`), live thumbnail preview, and immediate **Apply** button (on macOS, stages a self-cleaning LaunchAgent automatically if the target user is not currently logged into a GUI session).
- **User Setup Scripts**: Per-user developer setup (`user_dev_install`: Claude Code, OpenCode, Antigravity CLI / `agy`, VS Code & VSCodium extensions, `git-xet`) and Windows per-user debloat (`winuser_account_debloat.bat`). Pre-selected and queued automatically for newly created standard users.
- **Privacy & First-Login Onboarding** *(collapsible drawer)*:
  - Per-OS checkboxes to skip onboarding wizards and disable tracking/telemetry, with **Disable All** and immediate **Apply Now** (`POST /api/users/apply-privacy`):
    - **Windows**: Skip First-Login OOBE & Welcome Wizard, Disable Advertising ID/Tailored Experiences/Feedback, Disable Location Services, Disable Online Speech/Inking/Typing, Disable App Launch & Activity Tracking.
    - **macOS**: Skip Setup Assistant & MiniBuddy (Apple ID / Age / Liquid Glass), Disable Siri, Disable Personalized Ads & Diagnostics, Disable Apple Intelligence Auto-Opt-In & Spotlight Suggestions, Disable Screen Time onboarding.
    - **Linux**: Skip First-Login Welcome Wizard / GNOME Initial Setup, Disable Telemetry/Ubuntu Report/KDE Feedback, Disable Location Services & Recent Files tracking.
- **Git Identity & SSH Key** *(collapsible drawer)*:
  - Sets per-user `git config --global user.name` and `user.email`.
  - **Ed25519 SSH Key Inspector & Generator**: Checks whether `~/.ssh/id_ed25519.pub` (or `id_rsa.pub`) exists, generates a brand-new per-machine Ed25519 keypair with proper ownership & `700`/`600` permissions if missing, and offers 1-click **Copy Public Key** for GitHub/GitLab/servers.
- **OS Tweak Overrides** *(collapsible drawer)*:
  - Override any system-wide tweak individually for this user (**Inherit / On / Off**).

---

## Step 3 — Review, Live Execution, Logs & Power Actions

- **Execution Plan Preview**: Toggle **Show Commands** to inspect every shell/registry command before running.
- **After Setup Finishes (Power Action)**: Choose **Keep On**, **Standby**, or **Shut Down** (can be changed even while a run is already in progress). Optionally guard with *"Only run power action if all steps succeed"*. When the run finishes, a **30-second cancelable countdown** is shown after the run log has been flushed to disk.
- **Completion Banner**: Displays a prominent emerald (all succeeded) or amber (warnings/failures) banner with total duration, live *"finished X ago"* timer, **View Log**, **Re-Scan**, **Retry Failed**, and confirm/dismiss buttons in both the top banner and sticky bottom bar.
- **Saved Run Logs**: Every run automatically writes a timestamped log to `logs/crossos_run_YYYYMMDD_HHMMSS.log` (git-ignored) that you can view, filter, or download at any time — even after a shutdown or reboot.

---

## PC Migration (Export / Import Profile JSON)

Click **Export JSON** in the top bar to save `crossos-profile-<os>.json` (`crossos_profile_version: 2`).

**Included in Export:**
- Selected apps & system settings, pinned Dock/Taskbar apps, default Terminal/CMD folder, shared writable folder per OS, Linux Snap cleanup choices
- System-wide OS tweak selections and post-run power preferences
- `users_blueprint` for every local account: username, shown name, admin/standard role, selected per-user scripts, avatar path, wallpaper path, Git name/email, privacy options, and per-user OS tweak overrides

**Never Included in Export (by design):**
- User passwords
- Private SSH keys (each machine generates its own unique Ed25519 keypair)

When you **Import JSON** on a brand-new PC, any accounts from `users_blueprint` that do not exist yet appear in an **Imported PC Profile — Users Not Yet Created** banner in Step 2: type a password for each account and click **Create & Restore** to recreate the user with all its saved settings!

---

## Security & Architecture Notes

- **Localhost only**: Binds exclusively to `127.0.0.1` and validates the HTTP `Host` header.
- **Per-session authentication**: Every API and SSE request requires a cryptographically random session token (`X-CrossOS-Token` or tokenized URL).
- **Safe local image preview**: `/api/files/image` strictly restricts serving to validated image extensions (`.jpg`, `.jpeg`, `.png`, `.webp`, `.bmp`) ≤ 25 MB.
- **Unattended macOS `.pkg` installs**: `MacSudoManager` stores the admin password only in a `0700` temporary askpass script + `sudo -A` shim (auto-cleaned on exit via `atexit`) so `.pkg` casks like TeamViewer and VeraCrypt/FUSE-T never stall waiting for a hidden TTY prompt. If not unlocked in advance, it falls back cleanly to a native macOS `osascript` password dialog.
