# 10 — Day-to-Day Common Apps & User Management

This guide documents the **Day-to-Day Common Apps** installers (`10x_install_commonapps`) and the **Local User Account Management** scripts (`admin_manage_user`) across Windows, Linux, and macOS.

You can run all of these either from the **CrossOS Setup Control Center** (recommended — see [02 — Control Center Guide](02_control_center_guide.md)) or directly as standalone CLI scripts from an admin account.

---

## Day-to-Day Common Apps (`10x_install_commonapps`)

Each OS script silently installs the same curated suite of **14 free, cross-platform desktop applications** system-wide for **all users** (run from an admin account):

| # | Application | Purpose | Windows (`10w`) | Linux (`10l`, Snap-Free) | macOS (`10m`, Homebrew) |
| --- | --- | --- | --- | --- | --- |
| 1 | **Audacity + FFmpeg** | Multi-track audio editor with FFmpeg import/export pre-enabled | `installer_win_audacity.bat` (installs Audacity + FFmpeg + configures `audacity.cfg`) | `install_app_audacity.sh` (`apt` Audacity + FFmpeg) | `install_app_audacity.sh` (Homebrew FFmpeg + Audacity + links dylibs into `/Library/Application Support/audacity/libs/`) |
| 2 | **Mozilla Firefox** | Privacy-focused web browser | `winget` (`Mozilla.Firefox`, machine scope) | Official Mozilla APT `.deb` repo (never Snap) | `brew install --cask firefox` |
| 3 | **GIMP** | Raster image editor | `winget` (`GIMP.GIMP.3` / `GIMP.GIMP`) | `apt` (`gimp`) | `brew install --cask gimp` |
| 4 | **Krita** | Digital painting & illustration studio | `winget` (`KDE.Krita`) | `apt` (`krita`) | `brew install --cask krita` |
| 5 | **LibreOffice** | Full office suite | `winget` (`TheDocumentFoundation.LibreOffice`) | `apt` (`libreoffice`) | `brew install --cask libreoffice` |
| 6 | **mpv** | Lightweight high-performance media player | `winget` (`shinchiro.mpv`) | `apt` (`mpv`) | `brew install --formula mpv` *(see note below)* |
| 7 | **OBS Studio** | Screen recording & streaming | `winget` (`OBSProject.OBSStudio`) | `apt` (`obs-studio`) | `brew install --cask obs` |
| 8 | **Pinta** | Lightweight Paint.NET-style image editor | `winget` (`Pinta.Pinta`) | `install_app_pinta.sh` (native `.deb` / PPA, snap-free) | `brew install --cask pinta` |
| 9 | **Signal** | End-to-end encrypted messenger | `installer_win_signal.bat` (all-users machine install) | Official Signal APT repo (`signal-desktop`) | `brew install --cask signal` |
| 10 | **TeamViewer** | Remote desktop support | `winget` (`TeamViewer.TeamViewer`) | Official TeamViewer `.deb` | `brew install --cask teamviewer` |
| 11 | **VeraCrypt** | Cross-platform disk & container encryption | `winget` (`IDRIX.VeraCrypt`) | Official VeraCrypt `.deb` | `brew install --cask veracrypt-fuse-t` *(kext-less FUSE-T)* |
| 12 | **VLC** | Universal media player | `winget` (`VideoLAN.VLC`) | `apt` (`vlc`) | `brew install --cask vlc` |
| 13 | **Visual Studio Code** | Code editor / IDE | `winget` (`Microsoft.VisualStudioCode`, system scope) | Official Microsoft APT repo (`code`) | `brew install --cask visual-studio-code` |
| 14 | **Kate** | Fast multi-document text editor by KDE | `winget` (`KDE.Kate`) | `apt` (`kate`) | `brew install --cask kate` |

### Platform Notes
- **macOS `mpv`**: Homebrew disabled the `stolendata-mpv` cask due to macOS Gatekeeper code-signing rules, so `10m_install_commonapps.sh` and the Control Center install the official Homebrew **`mpv` formula** cleanly (`brew install --formula mpv`).
- **macOS VeraCrypt**: Uses the kext-less **`veracrypt-fuse-t`** cask so it installs silently on Apple Silicon without needing to lower macOS Recovery Security settings. If legacy `veracrypt` (macFUSE) is already installed, it upgrades it in place.
- **macOS Silent Mode**: All macOS scripts disable Homebrew 6.0+/7.0+ interactive ask prompts (`unset HOMEBREW_ASK`, `export HOMEBREW_NO_ASK=1`, `export NONINTERACTIVE=1`) and keep `sudo` alive cleanly so `.pkg` casks (TeamViewer, VeraCrypt/FUSE-T) install without stalling.
- **Linux Snap-Free Policy**: `10l_install_commonapps.sh` installs every app via native `.deb` / official vendor APT repositories (zero Snap packages) and also activates the **Windows-style Alt+Tab task switcher** system-wide (`lin/settings/admin_set_windows_taskswitcher.sh`).
- **Additional Optional Linux Installers** (available in `lin/installers/` and the Control Center): Blender, Brave Browser, Chromium, Okular, Filelight, Docker Engine, NVIDIA Container Toolkit, Node.js 24 LTS, VirtualBox, and Logitech M705 X11 volume buttons.

### Standalone CLI Execution
```bat
:: Windows (Administrator terminal)
cd C:\shared\crossos_setup\win
10w_install_commonapps.bat
```
```bash
# Linux (Admin account)
cd /shared/crossos_setup/lin
./10l_install_commonapps.sh

# macOS (Admin account — do NOT prefix with sudo)
cd /Users/Shared/crossos_setup/mac
./10m_install_commonapps.sh
```

---

## Local User Account Management (`admin_manage_user`)

CrossOS Setup follows a **least-privilege security model**: install apps from an Admin account, and do your everyday work and coding in a **Standard (non-admin)** user account.

All three OSes include an `admin_manage_user` script supporting both CLI arguments and interactive prompts:

### CLI Usage
```bat
:: Windows (Administrator terminal)
cd C:\shared\crossos_setup\win
admin_manage_user.bat create <username> <password>
admin_manage_user.bat delete <username>
admin_manage_user.bat
```
```bash
# Linux (Admin account)
cd /shared/crossos_setup/lin
sudo ./admin_manage_user.sh create <username> <password>
sudo ./admin_manage_user.sh delete <username>
sudo ./admin_manage_user.sh

# macOS (Admin account)
cd /Users/Shared/crossos_setup/mac
./admin_manage_user.sh create <username> <password>
./admin_manage_user.sh delete <username>
./admin_manage_user.sh
```

### What Happens Automatically When Creating a User

- **Windows (`win/admin_manage_user.bat`)**:
  - Uses locale-independent Windows SIDs (`S-1-5-32-545` for Users) so it works on any Windows language.
  - Removes pre-provisioned consumer bloatware packages system-wide and disables Windows Consumer Features (`DisableWindowsConsumerFeatures=1`).
  - Skips the Windows first-login OOBE privacy wizard (`DisablePrivacyExperience=1`, `SkipUserOOBE=1`) and minimizes telemetry (`AllowTelemetry=0`, Activity History disabled).
  - Pre-configures `C:\Users\Default\NTUSER.DAT` with privacy-first defaults (Advertising ID, Tailored Experiences, Location, Online Speech, Inking/Typing, App Tracking, Feedback, and Welcome suggestions all OFF; file extensions ON; GameDVR/OneDrive auto-setup removed) and schedules `winuser_account_debloat.bat` on first login.
  - Deletes users cleanly including their full `Win32_UserProfile` directory, while protecting `Administrator`, `Guest`, `DefaultAccount`, `WDAGUtilityAccount`, `SYSTEM`, and the active admin.

- **macOS (`mac/admin_manage_user.sh`)**:
  - Creates a standard non-admin account via `sysadminctl -addUser` and immediately initializes its home skeleton via `createhomedir -c -u` so preferences can be applied before first login.
  - Bypasses the macOS Sequoia & **Tahoe (26)** first-login Setup Assistant (Apple Account, Age Group, Liquid Glass, Dark Mode, Touch ID, Siri, Privacy, Screen Time, Apple Intelligence) by copying only non-PII completion keys (`DidSee*`, `LastSeen*`, `MiniBuddy*`) from the admin's `com.apple.SetupAssistant.plist` and writing `com.apple.SetupAssistant.managed.plist` (`SkipSetupItems`).
  - Protects `root`, `nobody`, `Shared`, system UIDs `< 501`, and the active admin from deletion.

- **Linux (`lin/admin_manage_user.sh`)**:
  - Creates a standard non-admin user with `/bin/bash` and home directory, sets the password safely via `chpasswd`, and deletes users + home directories cleanly with protection for `root`, `nobody`, UIDs `< 1000`, and the active admin.

---

## Standalone OS Settings & Utility Scripts

All of these are also integrated into the Control Center UI, and can be run standalone if desired:

| OS | Script | Purpose |
| --- | --- | --- |
| **Windows** | `winuser_account_debloat.bat` | Per-user removal of Windows bloatware (OneDrive, Teams, Copilot, Xbox/GameBar, Bing, Clipchamp, etc.) & GameDVR disable. |
| **Windows** | `win/installers/admin_share_folder.bat [dir]` | Makes a folder (default `C:\shared`) writable by all local accounts with inheritable NTFS permissions and sanitizes existing contents & Git repos. |
| **Linux** | `lin/settings/admin_share_folder.sh [dir]` | Makes a folder (default `/shared`) writable by all local accounts (`setgid` + inheritable `setfacl` default ACLs) and sanitizes existing contents & Git repos. |
| **Linux** | `lin/settings/admin_set_windows_taskswitcher.sh` | Enables Windows-style Alt+Tab switching system-wide (GNOME dconf + KDE Plasma thumbnail grid). |
| **Linux** | `lin/settings/adminset_user_wallpaper.sh <user> <image>` | Sets a KDE Plasma wallpaper for a specific user from admin. |
| **Linux** | `lin/settings/admin_mouse_volbuttons.sh` | Maps Logitech M705 side mouse buttons 8/9 to Volume Down/Up on X11. |
| **Linux** | `lin/settings/user_autohide_taskbat.sh` | Auto-hides the KDE Plasma taskbar for the current user. |
| **Linux** | `lin/settings/user_set_taskswitcher_to_grid.sh` | Sets KDE KWin Alt+Tab layout to thumbnail grid for the current user. |
| **macOS** | `mac/settings/admin_share_folder.sh [dir]` | Makes a folder (default `/Users/Shared`) writable by all local accounts (`group:staff` inheritable ACLs) and sanitizes existing contents & Git repos. |
| **macOS** | `mac/settings/admin_mouse_scroll_windows.sh` | Disables macOS Natural scrolling globally (`0644` global plist + all local users). |
| **macOS** | `mac/settings/admin_autohide_menubar.sh` | Auto-hides the macOS top menu bar globally (Desktop & Full Screen) for all users. |
| **macOS** | `mac/installers/install_app_alttab.sh` | Silently installs AltTab for Windows-style Alt+Tab window switching on macOS. |
