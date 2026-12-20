#!/usr/bin/env python3
"""
CrossOS Setup — Zero-Dependency Central Web Application
Runs on Python 3.8+ using only the Python standard library.
Provides OS detection, installed-app scanning, grouped installers (System Settings,
Linux Snap Cleanup, Base Developer, IDE, Day-to-Day Tools), user creation/deletion,
per-user script assignment, dry-run plan preview, live SSE logs, sleep inhibition,
and post-install re-scan verification.
"""

from __future__ import annotations

import argparse
import atexit
import ctypes
import glob
import hashlib
import http.server
import io
import json
import os
import platform
import plistlib
import queue
import re
import secrets
import shutil
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
import zipfile
import tarfile
from datetime import datetime
from pathlib import Path

APP_VERSION = "1.7.0"
REPO_ROOT = Path(__file__).resolve().parent
APP_DIR = REPO_ROOT / "app"
LOGS_DIR = REPO_ROOT / "logs"
PROFILE_DIR = REPO_ROOT / "profile"
PROFILE_JSON_PATH = PROFILE_DIR / "profile.json"
PROFILE_ASSETS_DIR = PROFILE_DIR / "assets"
APPLIED_RECEIPTS_PATH = PROFILE_DIR / ".applied_state.json"
LOG_FILENAME_RE = re.compile(r"^crossos_run_[0-9]{8}_[0-9]{6}(?:_[0-9]+)?\.log$")
VALID_POWER_ACTIONS = ("none", "standby", "shutdown")
GITHUB_REPO = "loscrossos/crossos_setup"
GITHUB_COMMIT_API = f"https://api.github.com/repos/{GITHUB_REPO}/commits/main"
GITHUB_ZIP_URL = f"https://github.com/{GITHUB_REPO}/archive/refs/heads/main.zip"
GITHUB_TAR_URL = f"https://github.com/{GITHUB_REPO}/archive/refs/heads/main.tar.gz"


def get_local_commit_sha() -> str:
    if (REPO_ROOT / ".git").exists() and shutil.which("git"):
        rc, out, _ = run_quick(["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], timeout=5)
        if rc == 0 and out:
            return out.strip()
    marker = REPO_ROOT / ".crossos_commit"
    if marker.is_file():
        return marker.read_text(encoding="utf-8", errors="replace").strip()
    return ""


def check_repo_update() -> dict:
    """Compare local repo HEAD with GitHub main branch (non-blocking, gracefully handles offline)."""
    local_sha = get_local_commit_sha()
    result = {
        "checked": True,
        "available": False,
        "local_sha": local_sha[:7] if local_sha else "",
        "remote_sha": "",
        "remote_message": "",
        "error": "",
    }
    try:
        req = urllib.request.Request(
            GITHUB_COMMIT_API,
            headers={"User-Agent": f"CrossOS-Setup/{APP_VERSION}", "Accept": "application/vnd.github+json"},
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        remote_sha = (data.get("sha") or "").strip()
        msg = ((data.get("commit") or {}).get("message") or "").splitlines()[0].strip()
        result["remote_sha"] = remote_sha[:7]
        result["remote_message"] = msg
        if remote_sha and (not local_sha or not remote_sha.startswith(local_sha[:7])):
            result["available"] = True
    except Exception as exc:
        result["error"] = str(exc)
    return result


def apply_repo_update() -> tuple[bool, str]:
    """Update repository in-place via git pull (or tarball/zip fallback if downloaded without .git)."""
    if (REPO_ROOT / ".git").exists() and shutil.which("git"):
        rc, out, err = run_quick(["git", "-C", str(REPO_ROOT), "pull", "--ff-only"], timeout=60)
        if rc == 0:
            return True, (out or "Repository updated via git pull.")
        return False, (err or out or "git pull failed (local uncommitted changes?).")

    # Non-git install fallback: download latest archive and overlay files while preserving logs/
    try:
        remote_info = check_repo_update()
        tmp_dir = Path(tempfile.mkdtemp(prefix="crossos_upd_"))
        try:
            if OS_KEY == "windows":
                arc = tmp_dir / "main.zip"
                urllib.request.urlretrieve(GITHUB_ZIP_URL, arc)
                with zipfile.ZipFile(arc, "r") as zf:
                    zf.extractall(tmp_dir / "ext")
            else:
                arc = tmp_dir / "main.tar.gz"
                urllib.request.urlretrieve(GITHUB_TAR_URL, arc)
                with tarfile.open(arc, "r:gz") as tf:
                    tf.extractall(tmp_dir / "ext")
            inner = next((p for p in (tmp_dir / "ext").iterdir() if p.is_dir()), None)
            if not inner:
                return False, "Downloaded archive was empty."
            for item in inner.iterdir():
                if item.name in ("logs", "profile", ".git"):
                    continue
                dst = REPO_ROOT / item.name
                if item.is_dir():
                    shutil.copytree(item, dst, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, dst)
            if remote_info.get("remote_sha"):
                (REPO_ROOT / ".crossos_commit").write_text(remote_info["remote_sha"] + "\n", encoding="utf-8")
            return True, f"Updated to {remote_info.get('remote_sha') or 'latest main'}."
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
    except Exception as exc:
        return False, f"Self-update failed: {exc}"


def get_admin_desktop_icon_path() -> Path:
    if OS_KEY == "windows":
        return Path(os.environ.get("USERPROFILE", "")) / "Desktop" / "CrossOS Setup.lnk"
    admin_user = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
    if OS_KEY == "macos":
        home = Path(f"/Users/{admin_user}") if admin_user and admin_user != "root" else Path.home()
        return home / "Desktop" / "CrossOS Setup.command"
    home = Path(f"/home/{admin_user}") if admin_user and admin_user != "root" else Path.home()
    return home / "Desktop" / "crossos-setup.desktop"


def create_admin_desktop_shortcut() -> tuple[bool, str]:
    """Create a 1-click desktop launcher icon for the admin account to start CrossOS Setup Control Center."""
    target = get_admin_desktop_icon_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if OS_KEY == "windows":
            start_ps = str(REPO_ROOT / "start_win.ps1")
            env = os.environ.copy()
            env["CROSSOS_LNK"] = str(target)
            env["CROSSOS_START"] = start_ps
            env["CROSSOS_DIR"] = str(REPO_ROOT)
            ps = (
                "$ws = New-Object -ComObject WScript.Shell; "
                "$sc = $ws.CreateShortcut($env:CROSSOS_LNK); "
                "$sc.TargetPath = 'powershell.exe'; "
                "$sc.Arguments = '-NoProfile -ExecutionPolicy Bypass -File \"' + $env:CROSSOS_START + '\"'; "
                "$sc.WorkingDirectory = $env:CROSSOS_DIR; "
                "$sc.Description = 'CrossOS Setup Control Center (Admin)'; "
                "$sc.IconLocation = 'shell32.dll,21'; "
                "$sc.Save()"
            )
            rc, out, err = run_quick(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], timeout=15, env=env)
            return rc == 0, (f"Desktop shortcut created at {target}" if rc == 0 else (err or out or "Failed to create shortcut"))

        if OS_KEY == "macos":
            start_sh = str(REPO_ROOT / "start_mac.sh")
            content = f"#!/bin/bash\nexec bash \"{start_sh}\"\n"
            target.write_text(content, encoding="utf-8")
            os.chmod(target, 0o755)
            admin_user = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
            if admin_user and os.geteuid() == 0:
                run_quick(["chown", f"{admin_user}:staff", str(target)])
            return True, f"Desktop launcher created at {target}"

        # Linux (.desktop file)
        start_sh = str(REPO_ROOT / "start_linux.sh")
        desktop_txt = (
            "[Desktop Entry]\n"
            "Version=1.0\n"
            "Type=Application\n"
            "Name=CrossOS Setup\n"
            "Comment=CrossOS Setup Control Center (Admin)\n"
            f"Exec=bash -c '\"{start_sh}\"; read -p \"Press Enter to close...\"'\n"
            "Icon=preferences-system\n"
            "Terminal=true\n"
            "Categories=System;Settings;\n"
        )
        target.write_text(desktop_txt, encoding="utf-8")
        os.chmod(target, 0o755)
        admin_user = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
        if admin_user and admin_user != "root":
            run_quick(["chown", f"{admin_user}:{admin_user}", str(target)])
            if shutil.which("gio"):
                run_quick(["sudo", "-H", "-u", admin_user, "gio", "set", str(target), "metadata::trusted", "true"])
        return True, f"Desktop launcher created at {target}"
    except Exception as exc:
        return False, f"Failed to create desktop shortcut: {exc}"


class MacSudoManager:
    """Manages SUDO_ASKPASS on macOS so Homebrew .pkg casks (TeamViewer, VeraCrypt/FUSE-T) never hang waiting for TTY input."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._password: str | None = None
        self._tmp_dir: Path | None = None
        self._askpass_path: Path | None = None
        atexit.register(self.cleanup)

    def _ensure_dir(self) -> Path:
        if self._tmp_dir is None or not self._tmp_dir.exists():
            d = Path(tempfile.mkdtemp(prefix="crossos_askpass_"))
            try:
                os.chmod(d, 0o700)
            except OSError:
                pass
            self._tmp_dir = d
        return self._tmp_dir

    def _write_script(self, content: str) -> Path:
        d = self._ensure_dir()
        p = d / "askpass.sh"
        p.write_text(content, encoding="utf-8")
        os.chmod(p, 0o700)
        self._askpass_path = p
        return p

    def is_cached(self) -> bool:
        with self._lock:
            return self._password is not None

    def set_password(self, password: str, verify: bool = True) -> tuple[bool, str]:
        if OS_KEY != "macos":
            return True, "Not macOS"
        if not password:
            return False, "Password cannot be empty."
        if verify:
            try:
                p = subprocess.run(
                    ["sudo", "-S", "-v"],
                    input=password + "\n",
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=15,
                )
                if p.returncode != 0:
                    return False, "Incorrect macOS admin password."
            except Exception as exc:
                return False, f"Failed to verify password: {exc}"
        with self._lock:
            self._password = password
            # Safely single-quote password for printf without shell expansion
            quoted = "'" + password.replace("'", "'\"'\"'") + "'"
            self._write_script(f"#!/bin/bash\nprintf '%s\\n' {quoted}\n")
        return True, "macOS admin password cached for unattended .pkg installs."

    def load_from_file(self, path_str: str) -> bool:
        if OS_KEY != "macos" or not path_str:
            return False
        p = Path(path_str)
        try:
            if not p.is_file():
                return False
            pw = p.read_text(encoding="utf-8").rstrip("\r\n")
        finally:
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
            try:
                if p.parent.name.startswith(("crossos_auth_", "crossos_auth.")):
                    p.parent.rmdir()
            except OSError:
                pass
        if not pw:
            return False
        ok, _ = self.set_password(pw, verify=False)
        return ok

    def export_to_temp_file(self) -> str:
        """Write cached password to a one-time 0600 temp file for preserving auth across self-update restart."""
        if OS_KEY != "macos":
            return ""
        with self._lock:
            if not self._password:
                return ""
            d = Path(tempfile.mkdtemp(prefix="crossos_auth_"))
            os.chmod(d, 0o700)
            p = d / "pass"
            p.write_text(self._password, encoding="utf-8")
            os.chmod(p, 0o600)
            return str(p)

    def get_askpass_path(self) -> str:
        if OS_KEY != "macos":
            return ""
        with self._lock:
            if self._askpass_path and self._askpass_path.exists():
                return str(self._askpass_path)
            # Fallback: native macOS GUI password dialog so brew .pkg casks NEVER hang silently in background!
            gui_script = (
                "#!/bin/bash\n"
                "osascript -e 'display dialog \"CrossOS Setup needs your macOS administrator password to install system packages (e.g. TeamViewer, VeraCrypt/FUSE-T):\" "
                "default answer \"\" with hidden answer with title \"CrossOS Setup\" buttons {\"Cancel\",\"OK\"} default button \"OK\"' "
                "-e 'text returned of result' 2>/dev/null\n"
            )
            return str(self._write_script(gui_script))

    def get_sudo_shim_dir(self) -> str:
        """Create a 0700 shim dir with a sudo wrapper that forwards to `/usr/bin/sudo -A` when SUDO_ASKPASS is set."""
        if OS_KEY != "macos":
            return ""
        with self._lock:
            d = self._ensure_dir()
            shim = d / "sudo"
            if not shim.exists():
                shim.write_text(
                    "#!/bin/bash\n"
                    "if [ -n \"${SUDO_ASKPASS:-}\" ]; then\n"
                    "  for a in \"$@\"; do\n"
                    "    case \"$a\" in -A|-S|-n) exec /usr/bin/sudo \"$@\" ;; esac\n"
                    "  done\n"
                    "  exec /usr/bin/sudo -A \"$@\"\n"
                    "fi\n"
                    "exec /usr/bin/sudo \"$@\"\n",
                    encoding="utf-8",
                )
                os.chmod(shim, 0o700)
            return str(d)

    def cleanup(self) -> None:
        with self._lock:
            self._password = None
            if self._tmp_dir and self._tmp_dir.exists():
                shutil.rmtree(self._tmp_dir, ignore_errors=True)
            self._tmp_dir = None
            self._askpass_path = None


MAC_SUDO = MacSudoManager()


# OS-specific Dock / Taskbar pin targets keyed by catalog item ID
APP_PIN_TARGETS: dict[str, dict] = {
    # Windows (.lnk candidates in Start Menu Programs or AUMID)
    "win_vscode": {"win_lnk": [r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Visual Studio Code\Visual Studio Code.lnk"]},
    "win_vscodium": {"win_lnk": [r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\VSCodium\VSCodium.lnk"]},
    "win_audacity": {"win_lnk": [r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Audacity.lnk"]},
    "win_firefox": {"win_lnk": [r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Firefox.lnk", r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Mozilla Firefox.lnk"]},
    "win_gimp": {"win_lnk": [r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\GIMP 3.lnk", r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\GIMP.lnk"]},
    "win_krita": {"win_lnk": [r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Krita.lnk"]},
    "win_libreoffice": {"win_lnk": [r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\LibreOffice\LibreOffice.lnk"]},
    "win_mpv": {"win_lnk": [r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\mpv.lnk"]},
    "win_obs": {"win_lnk": [r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\OBS Studio\OBS Studio (64bit).lnk", r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\OBS Studio\OBS Studio.lnk"]},
    "win_pinta": {"win_lnk": [r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Pinta.lnk"]},
    "win_signal": {"win_lnk": [r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Signal.lnk"]},
    "win_teamviewer": {"win_lnk": [r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\TeamViewer.lnk"]},
    "win_veracrypt": {"win_lnk": [r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\VeraCrypt\VeraCrypt.lnk"]},
    "win_vlc": {"win_lnk": [r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\VideoLAN\VLC media player.lnk"]},
    "win_kate": {"win_lnk": [r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Kate\Kate.lnk", r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Kate.lnk"]},
    # Linux (.desktop IDs)
    "lin_vscode": {"desktop": ["code.desktop"]},
    "lin_vscodium": {"desktop": ["codium.desktop"]},
    "lin_audacity": {"desktop": ["audacity.desktop"]},
    "lin_firefox": {"desktop": ["firefox.desktop"]},
    "lin_gimp": {"desktop": ["gimp.desktop"]},
    "lin_krita": {"desktop": ["org.kde.krita.desktop", "krita.desktop"]},
    "lin_libreoffice": {"desktop": ["libreoffice-startcenter.desktop", "libreoffice-writer.desktop"]},
    "lin_mpv": {"desktop": ["mpv.desktop"]},
    "lin_obs": {"desktop": ["com.obsproject.Studio.desktop"]},
    "lin_pinta": {"desktop": ["pinta.desktop"]},
    "lin_signal": {"desktop": ["signal-desktop.desktop"]},
    "lin_teamviewer": {"desktop": ["com.teamviewer.TeamViewer.desktop", "teamviewer.desktop"]},
    "lin_veracrypt": {"desktop": ["veracrypt.desktop"]},
    "lin_vlc": {"desktop": ["vlc.desktop"]},
    "lin_kate": {"desktop": ["org.kde.kate.desktop", "kate.desktop"]},
    "lin_blender": {"desktop": ["blender.desktop"]},
    "lin_brave": {"desktop": ["brave-browser.desktop"]},
    "lin_okular": {"desktop": ["org.kde.okular.desktop", "okularApplication_pdf.desktop"]},
    "lin_filelight": {"desktop": ["org.kde.filelight.desktop"]},
    # macOS (.app paths in /Applications)
    "mac_alttab": {"mac_app": "/Applications/AltTab.app"},
    "mac_vscode": {"mac_app": "/Applications/Visual Studio Code.app"},
    "mac_vscodium": {"mac_app": "/Applications/VSCodium.app"},
    "mac_audacity": {"mac_app": "/Applications/Audacity.app"},
    "mac_firefox": {"mac_app": "/Applications/Firefox.app"},
    "mac_gimp": {"mac_app": "/Applications/GIMP.app"},
    "mac_krita": {"mac_app": "/Applications/krita.app"},
    "mac_libreoffice": {"mac_app": "/Applications/LibreOffice.app"},
    "mac_obs": {"mac_app": "/Applications/OBS.app"},
    "mac_pinta": {"mac_app": "/Applications/Pinta.app"},
    "mac_signal": {"mac_app": "/Applications/Signal.app"},
    "mac_teamviewer": {"mac_app": "/Applications/TeamViewer.app"},
    "mac_veracrypt": {"mac_app": "/Applications/VeraCrypt.app"},
    "mac_vlc": {"mac_app": "/Applications/VLC.app"},
    "mac_kate": {"mac_app": "/Applications/kate.app"},
}


def ensure_logs_dir() -> Path:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    if OS_KEY != "windows":
        try:
            os.chmod(LOGS_DIR, 0o755)
        except OSError:
            pass
    return LOGS_DIR


def list_saved_logs() -> list[dict]:
    """Return metadata for all persisted run logs in LOGS_DIR (newest first)."""
    if not LOGS_DIR.exists():
        return []
    entries = []
    for p in sorted(LOGS_DIR.glob("crossos_run_*.log"), key=lambda x: x.stat().st_mtime, reverse=True):
        if not LOG_FILENAME_RE.match(p.name):
            continue
        try:
            st = p.stat()
            summary = ""
            # Read tail of file to extract summary line quickly
            with p.open("rb") as fh:
                if st.st_size > 4096:
                    fh.seek(-4096, os.SEEK_END)
                tail = fh.read().decode("utf-8", errors="replace")
            for line in reversed(tail.splitlines()):
                if "SUMMARY:" in line:
                    summary = line.split("SUMMARY:", 1)[1].strip()
                    break
            entries.append({
                "filename": p.name,
                "path": str(p),
                "size_bytes": st.st_size,
                "size_human": format_bytes(st.st_size),
                "modified": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                "summary": summary or "In progress / incomplete",
            })
        except OSError:
            pass
    return entries[:100]


def execute_os_power_action(action: str) -> tuple[bool, str]:
    """Trigger system standby (sleep) or shutdown (power off) for the current OS."""
    if action not in ("standby", "shutdown"):
        return False, f"Invalid power action: {action}"
    try:
        if OS_KEY == "windows":
            if action == "shutdown":
                rc, out, err = run_quick(["shutdown", "/s", "/t", "5", "/c", "CrossOS Setup completed."], timeout=10)
                return rc == 0, (out or err or "Windows shutdown scheduled (5s).")
            # Use .NET SetSuspendState('Suspend') so Windows sleeps instead of hibernating
            ps = "Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.Application]::SetSuspendState('Suspend', $false, $false)"
            subprocess.Popen(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return True, "Windows standby (sleep) initiated."
        if OS_KEY == "linux":
            if action == "shutdown":
                cmd = ["systemctl", "poweroff"] if shutil.which("systemctl") else ["shutdown", "-h", "now"]
                subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True, f"Linux shutdown initiated ({' '.join(cmd)})."
            cmd = ["systemctl", "suspend"] if shutil.which("systemctl") else ["pm-suspend"]
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True, f"Linux standby (sleep) initiated ({' '.join(cmd)})."
        # macOS
        if action == "shutdown":
            rc, _, _ = run_quick(["sudo", "-n", "shutdown", "-h", "now"], timeout=5)
            if rc == 0:
                return True, "macOS shutdown initiated via sudo shutdown."
            subprocess.Popen(
                ["osascript", "-e", 'tell app "System Events" to shut down'],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True, "macOS shutdown initiated via System Events."
        subprocess.Popen(["pmset", "sleepnow"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True, "macOS standby (sleep) initiated via pmset sleepnow."
    except Exception as exc:
        return False, f"Failed to execute power action '{action}': {exc}"


# ---------------------------------------------------------------------------
# OS & Environment Helpers
# ---------------------------------------------------------------------------

def detect_os_key() -> str:
    sys_name = platform.system().lower()
    if sys_name == "windows":
        return "windows"
    if sys_name == "darwin":
        return "macos"
    return "linux"


OS_KEY = detect_os_key()


def default_shared_writable_dir() -> str:
    if OS_KEY == "macos":
        return "/Users/Shared"
    if OS_KEY == "windows":
        return r"C:\shared"
    return "/shared"


def validate_shared_writable_dir(directory: str) -> tuple[bool, str]:
    """Validate and normalize a target shared writable folder path, rejecting root/system directories."""
    raw = (directory or "").strip()
    if not raw:
        return False, "Shared folder path cannot be empty."
    if OS_KEY == "windows":
        norm = raw.replace("/", "\\").rstrip("\\")
        if re.match(r"^[A-Za-z]:$", norm) or not re.match(r"^[A-Za-z]:\\", norm):
            return False, f"Please provide an absolute folder path (not a drive root): '{raw}'"
        protected = {
            r"c:\windows",
            r"c:\program files",
            r"c:\program files (x86)",
            r"c:\users",
            r"c:\programdata",
        }
        if norm.lower() in protected:
            return False, f"Refusing to recursively modify protected Windows system folder: '{norm}'"
        return True, norm

    norm = raw.rstrip("/") or "/"
    if not norm.startswith("/"):
        return False, f"Please provide an absolute folder path starting with '/': '{raw}'"
    protected = {
        "/", "/System", "/usr", "/bin", "/sbin", "/etc", "/var", "/private",
        "/Applications", "/Library", "/Users", "/Volumes", "/dev",
        "/lib", "/lib64", "/boot", "/proc", "/sys", "/opt", "/home", "/root", "/run",
    }
    if norm in protected or norm.startswith("/System/"):
        return False, f"Refusing to recursively modify protected system directory: '{norm}'"
    return True, norm


def run_quick(cmd, timeout: int = 12, env=None) -> tuple[int, str, str]:
    """Run a short detection command safely without raising."""
    try:
        kwargs = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "timeout": timeout,
        }
        if OS_KEY == "macos" and MAC_SUDO.is_cached():
            run_env = (env or os.environ).copy()
            run_env["SUDO_ASKPASS"] = MAC_SUDO.get_askpass_path()
            shim_dir = MAC_SUDO.get_sudo_shim_dir()
            if shim_dir and shim_dir not in run_env.get("PATH", ""):
                run_env["PATH"] = f"{shim_dir}:{run_env.get('PATH', '')}"
            kwargs["env"] = run_env
            if isinstance(cmd, list) and cmd and cmd[0] == "sudo" and not any(f in cmd for f in ("-A", "-S", "-n")):
                cmd = ["/usr/bin/sudo", "-A"] + cmd[1:]
        elif env is not None:
            kwargs["env"] = env
        if OS_KEY == "windows":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        p = subprocess.run(cmd, **kwargs)
        return p.returncode, p.stdout.strip(), p.stderr.strip()
    except Exception as exc:
        return -1, "", str(exc)


def get_winget_exe() -> str:
    if OS_KEY != "windows":
        return "winget"
    candidate = Path(os.environ.get("USERPROFILE", "")) / "AppData" / "Local" / "Microsoft" / "WindowsApps" / "winget.exe"
    if candidate.exists():
        return str(candidate)
    found = shutil.which("winget")
    return found or "winget"


def get_brew_exe() -> str:
    for path in ("/opt/homebrew/bin/brew", "/usr/local/bin/brew"):
        if os.path.exists(path):
            return path
    return shutil.which("brew") or "brew"


def is_admin() -> bool:
    if OS_KEY == "windows":
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    if OS_KEY == "linux":
        return os.geteuid() == 0
    # macOS: admin user should NOT run as root (Homebrew forbids root),
    # instead check membership in the 'admin' group.
    if os.geteuid() == 0:
        return True
    rc, out, _ = run_quick(["id", "-Gn"])
    return rc == 0 and "admin" in out.split()


def get_brew_user() -> str | None:
    """On macOS, if accidentally invoked via sudo, find the real admin user for brew."""
    if OS_KEY == "macos" and os.geteuid() == 0:
        return os.environ.get("SUDO_USER") or None
    return None


def detect_linux_de() -> str:
    if OS_KEY != "linux":
        return ""
    desktop = (
        os.environ.get("XDG_CURRENT_DESKTOP", "")
        + " "
        + os.environ.get("DESKTOP_SESSION", "")
    ).lower()
    if "kde" in desktop or "plasma" in desktop or shutil.which("plasmashell") or shutil.which("kwriteconfig6") or shutil.which("kwriteconfig5"):
        if "gnome" not in desktop:
            return "KDE Plasma"
    if "gnome" in desktop or "ubuntu" in desktop or shutil.which("gnome-shell"):
        return "GNOME"
    return "Linux Desktop"


def detect_gpu() -> tuple[str, bool]:
    """Return (gpu_label, has_nvidia)."""
    if OS_KEY == "windows":
        rc, out, _ = run_quick([
            "powershell", "-NoProfile", "-Command",
            "(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name) -join ', '"
        ], timeout=10)
        if rc == 0 and out:
            return out, ("nvidia" in out.lower())
        return "Unknown GPU", False
    if OS_KEY == "macos":
        arch = platform.machine().lower()
        if arch in ("arm64", "aarch64"):
            return "Apple Silicon (Metal)", False
        rc, out, _ = run_quick(["system_profiler", "SPDisplaysDataType"], timeout=10)
        m = re.search(r"Chipset Model:\s*(.+)", out)
        return (m.group(1).strip() if m else "macOS GPU"), False
    # Linux
    if shutil.which("nvidia-smi"):
        rc, out, _ = run_quick(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], timeout=6)
        if rc == 0 and out:
            return out.splitlines()[0].strip(), True
    if shutil.which("lspci"):
        rc, out, _ = run_quick(["lspci"], timeout=6)
        gpus = [line.split(":", 2)[-1].strip() for line in out.splitlines() if "VGA" in line or "3D controller" in line]
        if gpus:
            joined = ", ".join(gpus)
            return joined, ("nvidia" in joined.lower())
    return "Integrated / Unknown GPU", False


def get_system_info() -> dict:
    arch_raw = platform.machine().lower()
    arch = "arm64" if arch_raw in ("arm64", "aarch64") else ("x64" if arch_raw in ("amd64", "x86_64") else arch_raw)

    os_pretty = platform.platform()
    os_version = platform.version()
    if OS_KEY == "windows":
        rc, out, _ = run_quick([
            "powershell", "-NoProfile", "-Command",
            "$o = Get-CimInstance Win32_OperatingSystem; \"$($o.Caption) ($($o.Version))\""
        ], timeout=8)
        if rc == 0 and out:
            os_pretty = out
    elif OS_KEY == "macos":
        rc, ver, _ = run_quick(["sw_vers", "-productVersion"])
        rc2, name, _ = run_quick(["sw_vers", "-productName"])
        if rc == 0 and ver:
            os_version = ver
            os_pretty = f"{name or 'macOS'} {ver}"
    else:
        os_release = Path("/etc/os-release")
        if os_release.exists():
            txt = os_release.read_text(encoding="utf-8", errors="replace")
            m_name = re.search(r'^PRETTY_NAME="?([^"\n]+)"?', txt, re.M)
            m_ver = re.search(r'^VERSION_ID="?([^"\n]+)"?', txt, re.M)
            if m_name:
                os_pretty = m_name.group(1)
            if m_ver:
                os_version = m_ver.group(1)

    gpu_name, has_nvidia = detect_gpu()

    # Free disk space on system drive
    disk_target = os.environ.get("SystemDrive", "C:") + "\\" if OS_KEY == "windows" else "/"
    try:
        du = shutil.disk_usage(disk_target)
        free_gb = round(du.free / (1024 ** 3), 1)
        total_gb = round(du.total / (1024 ** 3), 1)
    except Exception:
        free_gb, total_gb = 0.0, 0.0

    # Package manager health
    if OS_KEY == "windows":
        wg = get_winget_exe()
        rc, out, _ = run_quick([wg, "--version"], timeout=8)
        pkg_mgr = {"name": "winget", "available": rc == 0, "version": out if rc == 0 else "not found"}
    elif OS_KEY == "macos":
        brew = get_brew_exe()
        rc, out, _ = run_quick([brew, "--version"], timeout=8)
        pkg_mgr = {"name": "Homebrew", "available": rc == 0, "version": out.splitlines()[0] if rc == 0 and out else "not found"}
    else:
        rc, out, _ = run_quick(["apt", "--version"], timeout=6)
        pkg_mgr = {"name": "apt", "available": rc == 0, "version": out.splitlines()[0] if rc == 0 and out else "not found"}

    warnings = []
    if free_gb and free_gb < 25:
        warnings.append(f"Low disk space ({free_gb} GB free). Full developer setup (especially CUDA/MSVC) can need 20+ GB.")
    if OS_KEY == "windows" and not is_admin():
        warnings.append("Not running as Administrator — machine-wide installs and user management will fail. Relaunch elevated.")
    if OS_KEY == "macos" and os.geteuid() == 0:
        warnings.append("Running as root on macOS — Homebrew refuses root; commands will automatically drop to your admin user where needed.")
    if not pkg_mgr["available"]:
        warnings.append(f"Package manager ({pkg_mgr['name']}) not detected yet.")

    needs_gui_admin_unlock = (
        (OS_KEY == "macos" and not MAC_SUDO.is_cached())
        or (OS_KEY == "linux" and os.geteuid() != 0)
    )

    return {
        "os": OS_KEY,
        "os_pretty": os_pretty,
        "os_version": os_version,
        "arch": arch,
        "desktop": detect_linux_de(),
        "gpu": gpu_name,
        "has_nvidia": has_nvidia,
        "free_gb": free_gb,
        "total_gb": total_gb,
        "is_admin": is_admin(),
        "is_root": (os.geteuid() == 0) if OS_KEY != "windows" else False,
        "current_user": os.environ.get("SUDO_USER") or os.environ.get("USER") or os.environ.get("USERNAME") or "admin",
        "pkg_mgr": pkg_mgr,
        "repo_root": str(REPO_ROOT),
        "app_version": APP_VERSION,
        "macos_sudo_cached": MAC_SUDO.is_cached() if OS_KEY == "macos" else True,
        "needs_gui_admin_unlock": needs_gui_admin_unlock,
        "desktop_icon_exists": get_admin_desktop_icon_path().exists(),
        "desktop_icon_path": str(get_admin_desktop_icon_path()),
        "default_shared_dir": default_shared_writable_dir(),
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Linux Snap Inspection
# ---------------------------------------------------------------------------

def dir_size_bytes(path: Path) -> int:
    total = 0
    try:
        for root, _dirs, files in os.walk(path, followlinks=False):
            for fname in files:
                fp = os.path.join(root, fname)
                try:
                    if not os.path.islink(fp):
                        total += os.path.getsize(fp)
                except OSError:
                    pass
    except OSError:
        pass
    return total


def format_bytes(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1024.0
        if n < 1024.0:
            return f"{n:.1f} {unit}"
    return f"{n:.1f} PB"


def inspect_snaps() -> dict:
    if OS_KEY != "linux":
        return {"supported": False, "snap_present": False, "snaps": [], "user_data": [], "has_firefox_snap": False, "nosnap_pinned": False}

    snap_bin = shutil.which("snap")
    snaps = []
    if snap_bin:
        rc, out, _ = run_quick(["snap", "list"], timeout=10)
        if rc == 0 and out:
            lines = out.splitlines()
            for line in lines[1:]:
                parts = line.split()
                if len(parts) >= 4:
                    snaps.append({
                        "name": parts[0],
                        "version": parts[1],
                        "rev": parts[2],
                        "publisher": parts[4] if len(parts) > 4 else "",
                    })

    user_data = []
    for snap_dir_str in sorted(glob.glob("/home/*/snap") + ["/root/snap", "/var/snap"]):
        p = Path(snap_dir_str)
        if p.exists() and p.is_dir():
            entries = [e.name for e in p.iterdir()] if p.is_dir() else []
            if entries:
                sz = dir_size_bytes(p)
                user_data.append({
                    "path": str(p),
                    "items": entries[:12],
                    "item_count": len(entries),
                    "size_bytes": sz,
                    "size_human": format_bytes(sz),
                })

    has_snapd = bool(snap_bin) or Path("/usr/bin/snap").exists() or Path("/var/lib/snapd").exists()
    nosnap_pinned = Path("/etc/apt/preferences.d/nosnap.pref").exists()
    has_firefox_snap = any(s["name"] == "firefox" for s in snaps)

    return {
        "supported": True,
        "snap_present": has_snapd or bool(snaps) or bool(user_data),
        "snaps": snaps,
        "user_data": user_data,
        "has_firefox_snap": has_firefox_snap,
        "nosnap_pinned": nosnap_pinned,
    }


# ---------------------------------------------------------------------------
# Fast Installed-Software Scanner (Single Batch Query per OS)
# ---------------------------------------------------------------------------

class InstalledScanner:
    def __init__(self) -> None:
        self.os = OS_KEY
        self.winget_text = ""
        self.dpkg_installed: set[str] = set()
        self.brew_formulae: set[str] = set()
        self.brew_casks: set[str] = set()
        self.refresh()

    def refresh(self) -> None:
        if self.os == "windows":
            wg = get_winget_exe()
            rc, out, _ = run_quick([wg, "list", "--disable-interactivity"], timeout=25)
            self.winget_text = out.lower() if rc == 0 else ""
        elif self.os == "linux":
            rc, out, _ = run_quick(["dpkg-query", "-W", "-f=${Package}\t${Status}\n"], timeout=10)
            self.dpkg_installed = set()
            if rc == 0:
                for line in out.splitlines():
                    if "\tinstall ok installed" in line:
                        self.dpkg_installed.add(line.split("\t", 1)[0].strip().lower())
        elif self.os == "macos":
            brew = get_brew_exe()
            brew_user = get_brew_user()
            prefix = ["sudo", "-u", brew_user] if brew_user else []
            rc1, out1, _ = run_quick(prefix + [brew, "list", "--formula"], timeout=15)
            rc2, out2, _ = run_quick(prefix + [brew, "list", "--cask"], timeout=15)
            self.brew_formulae = set(out1.split()) if rc1 == 0 else set()
            self.brew_casks = set(out2.split()) if rc2 == 0 else set()

    def has_cmd(self, name: str) -> bool:
        return shutil.which(name) is not None

    def has_winget_id(self, pkg_id: str) -> bool:
        return pkg_id.lower() in self.winget_text

    def has_dpkg(self, pkg: str) -> bool:
        return pkg.lower() in self.dpkg_installed

    def has_brew_formula(self, name: str) -> bool:
        return name in self.brew_formulae

    def has_brew_cask(self, name: str) -> bool:
        return name in self.brew_casks

    def has_path(self, *paths: str) -> bool:
        return any(os.path.exists(os.path.expandvars(p)) for p in paths)

    def check_windows_reg_dword(self, reg_path: str, value_name: str, expected: int) -> bool:
        if self.os != "windows":
            return False
        rc, out, _ = run_quick(["reg", "query", reg_path, "/v", value_name], timeout=5)
        if rc != 0:
            return False
        return (f"0x{expected:x}" in out.lower()) or bool(re.search(rf"\b{expected}\b", out))


# ---------------------------------------------------------------------------
# Catalog Definition (Grouped: System Settings, Base Dev, IDE, Day-to-Day)
# ---------------------------------------------------------------------------

def build_catalog(sys_info: dict, scanner: InstalledScanner) -> list[dict]:
    items: list[dict] = []

    def add(
        item_id: str,
        name: str,
        category: str,
        description: str,
        installed: bool,
        recommended: bool,
        presets: list[str],
        est_mb: int,
        command_preview: str,
        exec_spec: dict,
        status_detail: str = "",
        reboot_hint: bool = False,
    ) -> None:
        items.append({
            "id": item_id,
            "name": name,
            "category": category,
            "description": description,
            "installed": bool(installed),
            "recommended": bool(recommended),
            "presets": presets,
            "est_mb": est_mb,
            "command_preview": command_preview,
            "status_detail": status_detail or ("Installed" if installed else "Not installed"),
            "reboot_hint": reboot_hint,
            "pinnable": item_id in APP_PIN_TARGETS,
            "_exec": exec_spec,
        })

    # =======================================================================
    # WINDOWS CATALOG
    # =======================================================================
    if OS_KEY == "windows":
        wg = get_winget_exe()
        wg_flags = "-e --silent --accept-package-agreements --accept-source-agreements --scope machine --source winget"

        def wg_cmd(pkg_id: str, scope_machine: bool = True, extra: str = "") -> str:
            flags = wg_flags if scope_machine else "-e --silent --accept-package-agreements --accept-source-agreements --source winget"
            return f'"{wg}" install --id={pkg_id} {flags} {extra}'.strip()

        def wg_exec(pkg_id: str, scope_machine: bool = True) -> dict:
            return {"type": "winget", "id": pkg_id, "scope_machine": scope_machine}

        # --- System Settings ---
        dev_mode = scanner.check_windows_reg_dword(
            r"HKLM\SOFTWARE\Policies\Microsoft\Windows\Appx", "AllowDevelopmentWithoutDevLicense", 1
        ) and scanner.check_windows_reg_dword(
            r"HKLM\SYSTEM\CurrentControlSet\Control\FileSystem", "LongPathsEnabled", 1
        )
        add(
            "win_sys_dev_settings",
            "Windows Developer Mode, Long Paths & 8h Sleep",
            "system_settings",
            "Enables Developer Mode (symlinks for Python venvs), 260+ char long paths, 'Run as other user', file extensions, and 8h AC sleep timeout.",
            installed=dev_mode,
            recommended=True,
            presets=["ai_dev", "desktop"],
            est_mb=0,
            command_preview="reg add (Developer Mode, LongPaths, RunAsUser) + powercfg /change standby-timeout-ac 480",
            exec_spec={"type": "win_system_settings"},
            reboot_hint=True,
        )

        cloud_debloat = scanner.check_windows_reg_dword(
            r"HKLM\SOFTWARE\Policies\Microsoft\Windows\CloudContent", "DisableWindowsConsumerFeatures", 1
        )
        add(
            "win_sys_debloat",
            "Debloat Provisioned Windows Apps & Default Profile",
            "system_settings",
            "Removes pre-provisioned consumer bloatware system-wide and configures Default User defaults so all newly created accounts start clean.",
            installed=cloud_debloat,
            recommended=True,
            presets=["ai_dev", "desktop"],
            est_mb=0,
            command_preview="Remove-AppxProvisionedPackage + DisableWindowsConsumerFeatures + Default NTUSER.DAT + winuser_account_debloat.bat",
            exec_spec={"type": "win_system_debloat"},
        )

        # --- Base Developer ---
        msvc_ok = scanner.has_path(
            r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat",
            r"C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat",
        ) or scanner.has_winget_id("Microsoft.VisualStudio.2022.BuildTools")
        add(
            "win_msvc",
            "MSVC C++ Build Tools 2022 & Windows 11 SDK",
            "base_dev",
            "C/C++ compiler, CMake integration, and Windows 11 SDK required for building native Python AI wheels.",
            installed=msvc_ok,
            recommended=True,
            presets=["ai_dev"],
            est_mb=3200,
            command_preview='winget install Microsoft.VisualStudio.2022.BuildTools (VC Tools + Win11 SDK + CMake)',
            exec_spec={"type": "cmd", "command": f'"{wg}" install --id=Microsoft.VisualStudio.2022.BuildTools --force --override "--wait --passive --add Microsoft.VisualStudio.Component.VC.Tools.x86.x64 --add Microsoft.VisualStudio.Component.Windows11SDK.26100 --add Microsoft.VisualStudio.Component.VC.CMake.Project" -e --silent --accept-package-agreements --accept-source-agreements --source winget'},
            reboot_hint=True,
        )

        cuda_ok = scanner.has_cmd("nvcc") or scanner.has_winget_id("Nvidia.CUDA")
        add(
            "win_cuda",
            "NVIDIA GPU Driver & CUDA Toolkit",
            "base_dev",
            "GPU compute toolkit for PyTorch, LLMs, TTS, and AI model acceleration on NVIDIA GPUs.",
            installed=cuda_ok,
            recommended=sys_info["has_nvidia"],
            presets=["ai_dev"] if sys_info["has_nvidia"] else [],
            est_mb=3500,
            command_preview=wg_cmd("Nvidia.CUDA", scope_machine=False),
            exec_spec=wg_exec("Nvidia.CUDA", scope_machine=False),
            status_detail="Installed" if cuda_ok else ("NVIDIA GPU detected" if sys_info["has_nvidia"] else "No NVIDIA GPU detected"),
            reboot_hint=True,
        )

        py_versions = ["3.8", "3.9", "3.10", "3.11", "3.12", "3.13", "3.14"]
        py_found = [v for v in py_versions if scanner.has_winget_id(f"Python.Python.{v}") or scanner.has_path(rf"C:\Program Files\Python{v.replace('.', '')}\python.exe")]
        add(
            "win_python",
            "Python 3.8 – 3.14 + python3 Shortcut",
            "base_dev",
            "Installs Python 3.8 through 3.14 machine-wide plus C:\\Windows\\python3.exe symlink for cross-OS script compatibility.",
            installed=len(py_found) >= 5 and scanner.has_path(r"C:\Windows\python3.exe"),
            recommended=True,
            presets=["ai_dev"],
            est_mb=220,
            command_preview="winget install Python.Python.3.8 .. 3.14 (--scope machine) + mklink C:\\Windows\\python3.exe",
            exec_spec={"type": "win_python_all"},
            status_detail=f"Found {len(py_found)}/{len(py_versions)} versions ({', '.join(py_found)})" if py_found else "Not installed",
        )

        add(
            "win_git",
            "Git + Git LFS + Git Xet (System-Wide)",
            "base_dev",
            "Git configured with LF line endings, long paths, system Git LFS, bash/sh shims, and Hugging Face Git Xet.",
            installed=scanner.has_cmd("git") and scanner.has_cmd("git-lfs"),
            recommended=True,
            presets=["ai_dev"],
            est_mb=100,
            command_preview=str(REPO_ROOT / "win" / "installers" / "installer_win_git.bat"),
            exec_spec={"type": "script", "path": str(REPO_ROOT / "win" / "installers" / "installer_win_git.bat")},
        )

        add(
            "win_wget",
            "Wget",
            "base_dev",
            "Command-line file downloader (machine-wide with Users read/exec permission fix).",
            installed=scanner.has_cmd("wget") or scanner.has_winget_id("JernejSimoncic.Wget"),
            recommended=True,
            presets=["ai_dev"],
            est_mb=10,
            command_preview=wg_cmd("JernejSimoncic.Wget"),
            exec_spec=wg_exec("JernejSimoncic.Wget"),
        )

        add(
            "win_gh",
            "GitHub CLI (gh)",
            "base_dev",
            "Official command-line interface for GitHub repositories, PRs, and authentication.",
            installed=scanner.has_cmd("gh") or scanner.has_winget_id("GitHub.cli"),
            recommended=True,
            presets=["ai_dev"],
            est_mb=20,
            command_preview=wg_cmd("GitHub.cli"),
            exec_spec=wg_exec("GitHub.cli"),
        )

        add(
            "win_ffmpeg",
            "FFmpeg (Shared Build + DLL Symlinks)",
            "base_dev",
            "Shared FFmpeg build with global DLL symlinks in WinGet\\Links (also used by Audacity and AI audio/video libraries).",
            installed=scanner.has_cmd("ffmpeg") or scanner.has_winget_id("Gyan.FFmpeg.Shared"),
            recommended=True,
            presets=["ai_dev", "desktop"],
            est_mb=170,
            command_preview=str(REPO_ROOT / "win" / "installers" / "installer_win_ffmpeg.bat"),
            exec_spec={"type": "script", "path": str(REPO_ROOT / "win" / "installers" / "installer_win_ffmpeg.bat")},
        )

        add(
            "win_ag",
            "The Silver Searcher (ag)",
            "base_dev",
            "Ultra-fast terminal code search tool.",
            installed=scanner.has_cmd("ag") or scanner.has_winget_id("JFLarvoire.Ag"),
            recommended=True,
            presets=["ai_dev"],
            est_mb=5,
            command_preview=wg_cmd("JFLarvoire.Ag"),
            exec_spec=wg_exec("JFLarvoire.Ag"),
        )

        add(
            "win_espeak",
            "eSpeak-NG",
            "base_dev",
            "Phonemizer / speech synthesizer used by TTS and AI audio frameworks.",
            installed=scanner.has_cmd("espeak-ng") or scanner.has_winget_id("eSpeak-NG.eSpeak-NG"),
            recommended=True,
            presets=["ai_dev"],
            est_mb=15,
            command_preview=wg_cmd("eSpeak-NG.eSpeak-NG", scope_machine=False),
            exec_spec=wg_exec("eSpeak-NG.eSpeak-NG", scope_machine=False),
        )

        # --- IDEs ---
        add(
            "win_vscode",
            "Visual Studio Code",
            "ide",
            "Industry-standard cross-platform code editor (installed machine-wide for all users).",
            installed=scanner.has_cmd("code") or scanner.has_winget_id("Microsoft.VisualStudioCode") or scanner.has_path(r"C:\Program Files\Microsoft VS Code\Code.exe"),
            recommended=True,
            presets=["ai_dev", "desktop"],
            est_mb=120,
            command_preview=wg_cmd("Microsoft.VisualStudioCode"),
            exec_spec=wg_exec("Microsoft.VisualStudioCode"),
        )

        add(
            "win_vscodium",
            "VSCodium",
            "ide",
            "Telemetry-free open-source build of VS Code (installed machine-wide).",
            installed=scanner.has_cmd("codium") or scanner.has_winget_id("VSCodium.VSCodium") or scanner.has_path(r"C:\Program Files\VSCodium\VSCodium.exe"),
            recommended=True,
            presets=["ai_dev"],
            est_mb=110,
            command_preview=wg_cmd("VSCodium.VSCodium"),
            exec_spec=wg_exec("VSCodium.VSCodium"),
        )

        # --- Day-to-Day Common Apps ---
        win_common = [
            ("win_audacity", "Audacity (with FFmpeg Enabled)", "Audio editor with shared FFmpeg DLLs automatically linked at C:\\Program Files\\FFmpeg for Audacity.",
             scanner.has_winget_id("Audacity.Audacity") or scanner.has_path(r"C:\Program Files\Audacity\Audacity.exe"),
             190, str(REPO_ROOT / "win" / "installers" / "installer_win_audacity.bat"),
             {"type": "script", "path": str(REPO_ROOT / "win" / "installers" / "installer_win_audacity.bat")}),
            ("win_firefox", "Mozilla Firefox", "Privacy-focused cross-platform web browser.",
             scanner.has_winget_id("Mozilla.Firefox") or scanner.has_path(r"C:\Program Files\Mozilla Firefox\firefox.exe"),
             80, wg_cmd("Mozilla.Firefox"), wg_exec("Mozilla.Firefox")),
            ("win_gimp", "GIMP 3", "Open-source raster image editor.",
             scanner.has_winget_id("GIMP.GIMP.3") or scanner.has_path(r"C:\Program Files\GIMP 3\bin\gimp-3.exe"),
             350, wg_cmd("GIMP.GIMP.3"), wg_exec("GIMP.GIMP.3")),
            ("win_krita", "Krita", "Professional open-source digital painting & illustration studio.",
             scanner.has_winget_id("KDE.Krita") or scanner.has_path(r"C:\Program Files\Krita (x64)\bin\krita.exe"),
             220, wg_cmd("KDE.Krita"), wg_exec("KDE.Krita")),
            ("win_libreoffice", "LibreOffice", "Free, open-source office suite (Writer, Calc, Impress).",
             scanner.has_winget_id("TheDocumentFoundation.LibreOffice") or scanner.has_path(r"C:\Program Files\LibreOffice\program\soffice.exe"),
             450, wg_cmd("TheDocumentFoundation.LibreOffice"), wg_exec("TheDocumentFoundation.LibreOffice")),
            ("win_mpv", "mpv Media Player", "Lightweight media player with frame-by-frame stepping.",
             scanner.has_winget_id("shinchiro.mpv") or scanner.has_cmd("mpv"),
             60, wg_cmd("shinchiro.mpv"), wg_exec("shinchiro.mpv")),
            ("win_obs", "OBS Studio", "Open-source screen recorder and live streaming studio.",
             scanner.has_winget_id("OBSProject.OBSStudio") or scanner.has_path(r"C:\Program Files\obs-studio\bin\64bit\obs64.exe"),
             160, wg_cmd("OBSProject.OBSStudio"), wg_exec("OBSProject.OBSStudio")),
            ("win_pinta", "Pinta", "Fast, lightweight cross-platform image editor (Paint.NET alternative).",
             scanner.has_winget_id("Pinta.Pinta") or scanner.has_path(r"C:\Program Files\Pinta\bin\pinta.exe"),
             60, wg_cmd("Pinta.Pinta"), wg_exec("Pinta.Pinta")),
            ("win_signal", "Signal Messenger (All Users)", "End-to-end encrypted messaging app installed into C:\\Program Files\\Signal with All Users shortcut.",
             scanner.has_path(r"C:\Program Files\Signal\Signal.exe") or scanner.has_winget_id("OpenWhisperSystems.Signal"),
             150, str(REPO_ROOT / "win" / "installers" / "installer_win_signal.bat"),
             {"type": "script", "path": str(REPO_ROOT / "win" / "installers" / "installer_win_signal.bat")}),
            ("win_teamviewer", "TeamViewer", "Cross-platform remote desktop access.",
             scanner.has_winget_id("TeamViewer.TeamViewer") or scanner.has_path(r"C:\Program Files\TeamViewer\TeamViewer.exe"),
             90, wg_cmd("TeamViewer.TeamViewer"), wg_exec("TeamViewer.TeamViewer")),
            ("win_veracrypt", "VeraCrypt", "Open-source disk and container encryption.",
             scanner.has_winget_id("IDRIX.VeraCrypt") or scanner.has_path(r"C:\Program Files\VeraCrypt\VeraCrypt.exe"),
             40, wg_cmd("IDRIX.VeraCrypt"), wg_exec("IDRIX.VeraCrypt")),
            ("win_vlc", "VLC Media Player", "Universal cross-platform media player.",
             scanner.has_winget_id("VideoLAN.VLC") or scanner.has_path(r"C:\Program Files\VideoLAN\VLC\vlc.exe"),
             60, wg_cmd("VideoLAN.VLC"), wg_exec("VideoLAN.VLC")),
            ("win_kate", "Kate Text Editor", "Fast, powerful multi-document text editor by KDE.",
             scanner.has_winget_id("KDE.Kate") or scanner.has_path(r"C:\Program Files\Kate\bin\kate.exe"),
             80, wg_cmd("KDE.Kate"), wg_exec("KDE.Kate")),
        ]
        for cid, cname, cdesc, cinst, cmb, cprev, cexec in win_common:
            add(cid, cname, "day_to_day", cdesc, cinst, True, ["ai_dev", "desktop"], cmb, cprev, cexec)

    # =======================================================================
    # LINUX CATALOG
    # =======================================================================
    elif OS_KEY == "linux":
        lin = REPO_ROOT / "lin"

        # --- System Settings ---
        sleep_ok = False
        sudo_u = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
        u_home = Path(f"/home/{sudo_u}") if sudo_u and sudo_u != "root" else Path.home()
        for cfg_rel, needle in ((".config/powerdevilrc", "28800"), (".config/powermanagementprofilesrc", "28800000")):
            p_cfg = u_home / cfg_rel
            if p_cfg.is_file():
                try:
                    if needle in p_cfg.read_text(encoding="utf-8", errors="ignore"):
                        sleep_ok = True
                except OSError:
                    pass
        if not sleep_ok and shutil.which("gsettings") and sudo_u:
            rc_gs, out_gs, _ = run_quick(["sudo", "-H", "-u", sudo_u, "gsettings", "get", "org.gnome.settings-daemon.plugins.power", "sleep-inactive-ac-timeout"], timeout=4)
            if rc_gs == 0 and "28800" in out_gs:
                sleep_ok = True
        add(
            "lin_sleeptime",
            "Extended Sleep Settings (8h AC)",
            "system_settings",
            "Configures 8-hour sleep timeout so long builds and AI jobs do not suspend overnight.",
            installed=sleep_ok,
            recommended=True,
            presets=["ai_dev", "desktop"],
            est_mb=0,
            command_preview=str(lin / "installers" / "linux_setup_sleeptime.sh"),
            exec_spec={"type": "script", "path": str(lin / "installers" / "linux_setup_sleeptime.sh")},
            status_detail="Enabled (8h AC)" if sleep_ok else "Not configured",
        )

        add(
            "lin_docker",
            "Docker Engine (Optional)",
            "system_settings",
            "Installs Docker CE from the official Docker apt repository (snap-free).",
            installed=scanner.has_cmd("docker"),
            recommended=False,
            presets=[],
            est_mb=400,
            command_preview=str(lin / "installers" / "install_docker.sh"),
            exec_spec={"type": "script", "path": str(lin / "installers" / "install_docker.sh")},
        )

        add(
            "lin_docker_cuda",
            "NVIDIA Container Toolkit for Docker (Optional)",
            "system_settings",
            "Enables GPU passthrough inside Docker containers on NVIDIA systems.",
            installed=scanner.has_dpkg("nvidia-container-toolkit"),
            recommended=False,
            presets=[],
            est_mb=80,
            command_preview=str(lin / "installers" / "install_docker_cuda_toolkit.sh"),
            exec_spec={"type": "script", "path": str(lin / "installers" / "install_docker_cuda_toolkit.sh")},
        )

        add(
            "lin_nodejs",
            "Node.js 24 LTS (Optional)",
            "system_settings",
            "Installs Node.js 24 LTS via NodeSource apt repository.",
            installed=scanner.has_cmd("node"),
            recommended=False,
            presets=[],
            est_mb=120,
            command_preview=str(lin / "installers" / "install_nodejs.sh"),
            exec_spec={"type": "script", "path": str(lin / "installers" / "install_nodejs.sh")},
        )

        add(
            "lin_m705",
            "Logitech M705 Volume Buttons (X11 Optional)",
            "system_settings",
            "Maps Logitech M705 side mouse buttons 8/9 to Volume Down/Up on X11 sessions.",
            installed=Path("/usr/share/X11/xorg.conf.d/90-logitech-m705-volume.conf").exists(),
            recommended=False,
            presets=[],
            est_mb=0,
            command_preview=str(lin / "settings" / "admin_mouse_volbuttons.sh"),
            exec_spec={"type": "script", "path": str(lin / "settings" / "admin_mouse_volbuttons.sh")},
        )

        # --- Base Developer ---
        add(
            "lin_compilers",
            "C/C++ Compilers, CMake & Dev Headers",
            "base_dev",
            "build-essential, cmake, gcc, dkms, kernel headers, libssl-dev, libffi-dev, software-properties-common, unzip.",
            installed=scanner.has_cmd("gcc") and scanner.has_cmd("g++") and scanner.has_cmd("cmake"),
            recommended=True,
            presets=["ai_dev"],
            est_mb=450,
            command_preview="apt install -y build-essential cmake gcc make perl dkms linux-headers-$(uname -r) apt-transport-https libssl-dev libffi-dev software-properties-common unzip",
            exec_spec={"type": "bash", "command": "export DEBIAN_FRONTEND=noninteractive; apt-get update && apt-get install -y build-essential cmake gcc make perl dkms linux-headers-$(uname -r) apt-transport-https libssl-dev libffi-dev software-properties-common unzip"},
        )

        add(
            "lin_gpu_cuda",
            "NVIDIA Drivers & CUDA Toolkit",
            "base_dev",
            "Autoinstalls proprietary NVIDIA drivers, enables GPU persistence, and installs CUDA Toolkit.",
            installed=scanner.has_cmd("nvidia-smi") and scanner.has_cmd("nvcc"),
            recommended=sys_info["has_nvidia"],
            presets=["ai_dev"] if sys_info["has_nvidia"] else [],
            est_mb=3500,
            command_preview=f"ubuntu-drivers autoinstall && {lin / 'installers' / 'install_cuda.sh'}",
            exec_spec={"type": "bash", "command": f'export DEBIAN_FRONTEND=noninteractive; apt-get install -y software-properties-gtk || true; ubuntu-drivers autoinstall || true; nvidia-smi -pm 1 || true; "{lin / "installers" / "install_cuda.sh"}"'},
            status_detail="Installed" if (scanner.has_cmd("nvidia-smi") and scanner.has_cmd("nvcc")) else ("NVIDIA GPU detected" if sys_info["has_nvidia"] else "No NVIDIA GPU detected"),
            reboot_hint=True,
        )

        py_vers = ["3.10", "3.11", "3.12", "3.13", "3.14"]
        py_found = [v for v in py_vers if scanner.has_cmd(f"python{v}")]
        add(
            "lin_python",
            "Python 3.8 – 3.14 (Deadsnakes PPA) + pip",
            "base_dev",
            "Installs multiple Python versions with venv/dev headers and python-is-python3.",
            installed=len(py_found) >= 3 and scanner.has_cmd("python3"),
            recommended=True,
            presets=["ai_dev"],
            est_mb=350,
            command_preview="add-apt-repository ppa:deadsnakes/ppa + apt install python3.8..3.14 + python3-pip python-is-python3",
            exec_spec={"type": "bash", "command": "export DEBIAN_FRONTEND=noninteractive; add-apt-repository -y ppa:deadsnakes/ppa || true; apt-get update; for v in 3.8 3.9 3.10 3.11 3.12 3.13 3.14; do apt-get install -y python${v} python${v}-venv python${v}-dev 2>/dev/null || true; done; apt-get install -y python3-pip python-is-python3"},
            status_detail=f"Found: {', '.join(py_found)}" if py_found else "Not installed",
        )

        add(
            "lin_git_stack",
            "Git + Git LFS + Git Xet + GitHub CLI",
            "base_dev",
            "Git (system LF line endings), Git LFS, Hugging Face Git Xet (snap-free binary), gh, wget, curl.",
            installed=scanner.has_cmd("git") and scanner.has_cmd("git-lfs") and scanner.has_cmd("gh") and scanner.has_cmd("git-xet"),
            recommended=True,
            presets=["ai_dev"],
            est_mb=120,
            command_preview="apt install git git-lfs gh wget curl + git config --system core.autocrlf input + git-xet install",
            exec_spec={"type": "bash", "command": "export DEBIAN_FRONTEND=noninteractive; apt-get install -y git git-lfs gh wget curl; git config --system core.autocrlf input; git lfs install --system; curl --proto '=https' --tlsv1.2 -sSf https://raw.githubusercontent.com/huggingface/xet-core/refs/heads/main/git_xet/install.sh | sh"},
        )

        add(
            "lin_dev_utils",
            "FFmpeg, eSpeak-NG, Silver Searcher (ag), GParted & KRename",
            "base_dev",
            "Essential CLI & utility tools for AI audio/video, fast code search, disk partitioning, and batch renaming.",
            installed=scanner.has_cmd("ffmpeg") and scanner.has_cmd("espeak-ng") and scanner.has_cmd("ag"),
            recommended=True,
            presets=["ai_dev"],
            est_mb=150,
            command_preview="apt install -y ffmpeg espeak-ng silversearcher-ag gparted krename",
            exec_spec={"type": "bash", "command": "export DEBIAN_FRONTEND=noninteractive; apt-get install -y ffmpeg espeak-ng silversearcher-ag gparted krename"},
        )

        # --- IDEs ---
        add(
            "lin_vscode",
            "Visual Studio Code (.deb)",
            "ide",
            "Native .deb from Microsoft's official apt repository (snap-free).",
            installed=scanner.has_dpkg("code") or scanner.has_cmd("code"),
            recommended=True,
            presets=["ai_dev", "desktop"],
            est_mb=130,
            command_preview=str(lin / "installers" / "install_app_vscode.sh"),
            exec_spec={"type": "script", "path": str(lin / "installers" / "install_app_vscode.sh")},
        )

        add(
            "lin_vscodium",
            "VSCodium (.deb)",
            "ide",
            "Telemetry-free open-source VS Code build via official .deb repository.",
            installed=scanner.has_dpkg("codium") or scanner.has_cmd("codium"),
            recommended=True,
            presets=["ai_dev"],
            est_mb=120,
            command_preview="Add paulcarroty vscodium apt repo + apt install -y codium",
            exec_spec={"type": "bash", "command": "export DEBIAN_FRONTEND=noninteractive; wget -qO - https://gitlab.com/paulcarroty/vscodium-deb-rpm-repo/raw/master/pub.gpg | gpg --dearmor | tee /usr/share/keyrings/vscodium-archive-keyring.gpg > /dev/null; rm -f /etc/apt/sources.list.d/archive_uri-https_paulcarroty_gitlab_io_vscodium-deb-rpm-repo_debs-noble.list; echo 'deb [arch=amd64,arm64 signed-by=/usr/share/keyrings/vscodium-archive-keyring.gpg] https://paulcarroty.gitlab.io/vscodium-deb-rpm-repo/debs vscodium main' > /etc/apt/sources.list.d/vscodium.list; apt-get update && apt-get install -y codium"},
        )

        # --- Day-to-Day Common Apps (snap-free) ---
        lin_common = [
            ("lin_audacity", "Audacity (with FFmpeg Enabled)", "Audio editor + pavucontrol + FFmpeg shared libraries.", scanner.has_dpkg("audacity") and scanner.has_dpkg("ffmpeg"), True, ["ai_dev", "desktop"], 120, "install_app_audacity.sh"),
            ("lin_firefox", "Mozilla Firefox (.deb, Snap-Free)", "Official Mozilla apt repository pinned at priority 1000 so Ubuntu never pulls the snap.", scanner.has_dpkg("firefox") and Path("/etc/apt/preferences.d/mozilla").exists(), True, ["ai_dev", "desktop"], 100, "install_app_firefox.sh"),
            ("lin_gimp", "GIMP 3", "Open-source raster image editor.", scanner.has_dpkg("gimp"), True, ["ai_dev", "desktop"], 250, "install_app_gimp.sh"),
            ("lin_krita", "Krita", "Open-source digital painting studio.", scanner.has_dpkg("krita"), True, ["ai_dev", "desktop"], 220, "install_app_krita.sh"),
            ("lin_libreoffice", "LibreOffice (Writer, Calc, Impress)", "Lean LibreOffice suite without extra bloat.", scanner.has_dpkg("libreoffice-writer"), True, ["ai_dev", "desktop"], 380, "install_app_libreoffice.sh"),
            ("lin_mpv", "mpv Media Player", "Lightweight video player with frame-by-frame stepping.", scanner.has_dpkg("mpv"), True, ["ai_dev", "desktop"], 40, "install_app_mpv.sh"),
            ("lin_obs", "OBS Studio", "Screen recording & streaming studio (with Wayland portal & slurp).", scanner.has_dpkg("obs-studio"), True, ["ai_dev", "desktop"], 150, "install_app_obs.sh"),
            ("lin_pinta", "Pinta", "Lightweight image editor.", scanner.has_dpkg("pinta"), True, ["ai_dev", "desktop"], 50, "install_app_pinta.sh"),
            ("lin_signal", "Signal Messenger", "Official Signal apt repository.", scanner.has_dpkg("signal-desktop"), True, ["ai_dev", "desktop"], 140, "install_app_signalmessenger.sh"),
            ("lin_teamviewer", "TeamViewer", "Official TeamViewer .deb package.", scanner.has_dpkg("teamviewer"), True, ["ai_dev", "desktop"], 90, "install_app_teamviewer.sh"),
            ("lin_veracrypt", "VeraCrypt", "Open-source disk & container encryption.", scanner.has_dpkg("veracrypt"), True, ["ai_dev", "desktop"], 35, "install_app_veracrypt.sh"),
            ("lin_vlc", "VLC Media Player", "Universal media player.", scanner.has_dpkg("vlc"), True, ["ai_dev", "desktop"], 80, "install_app_vlc.sh"),
            ("lin_kate", "Kate Text Editor", "Fast, powerful multi-document editor by KDE.", scanner.has_dpkg("kate"), True, ["ai_dev", "desktop"], 60, "install_app_kate.sh"),
            # Extra optional Linux apps already in lin/installers/
            ("lin_blender", "Blender (Optional)", "3D creation suite.", scanner.has_dpkg("blender"), False, [], 350, "install_app_blender.sh"),
            ("lin_brave", "Brave Browser (Optional)", "Privacy-oriented Chromium browser.", scanner.has_dpkg("brave-browser"), False, [], 120, "install_app_brave.sh"),
            ("lin_okular", "Okular PDF Viewer (Optional)", "Universal document & PDF viewer.", scanner.has_dpkg("okular"), False, [], 70, "install_app_okular.sh"),
            ("lin_filelight", "Filelight Disk Visualizer (Optional)", "Interactive disk usage visualizer.", scanner.has_dpkg("filelight"), False, [], 25, "install_appfilelight.sh"),
        ]
        for cid, cname, cdesc, cinst, crec, cpre, cmb, script_name in lin_common:
            sp = str(lin / "installers" / script_name)
            add(cid, cname, "day_to_day", cdesc, cinst, crec, cpre, cmb, sp, {"type": "script", "path": sp})

    # =======================================================================
    # MACOS CATALOG
    # =======================================================================
    else:
        mac = REPO_ROOT / "mac"
        brew = get_brew_exe()

        def brew_formula_exec(formulae: list[str]) -> dict:
            return {"type": "brew_formula", "packages": formulae}

        def brew_cask_exec(token: str, app_path: str = "") -> dict:
            return {"type": "brew_cask", "token": token, "app_path": app_path}

        # --- System Settings ---
        rc_pm, out_pm, _ = run_quick(["pmset", "-g", "custom"])
        ac_block = ""
        if rc_pm == 0 and out_pm:
            m_ac = re.search(r"AC Power:(.*?)(?:\n\S|\Z)", out_pm, re.S)
            ac_block = m_ac.group(1) if m_ac else out_pm
        pm_sleep_ok = bool(re.search(r"\bsleep\s+480\b", ac_block)) and bool(re.search(r"\bdisplaysleep\s+30\b", ac_block))
        add(
            "mac_sleep",
            "Extended Sleep Settings (8h AC / 30m Display)",
            "system_settings",
            "Sets pmset sleep to 8 hours on power adapter so long compilations/AI jobs run uninterrupted.",
            installed=pm_sleep_ok,
            recommended=True,
            presets=["ai_dev", "desktop"],
            est_mb=0,
            command_preview="sudo pmset -c sleep 480 && sudo pmset -c displaysleep 30",
            exec_spec={"type": "bash", "command": "sudo pmset -c sleep 480 && sudo pmset -c displaysleep 30"},
            status_detail="Enabled (AC sleep 480m / display 30m)" if pm_sleep_ok else "Not configured",
        )

        add(
            "mac_alttab",
            "AltTab Windows-Style Window Switcher (All Users)",
            "system_settings",
            "Silently installs AltTab into /Applications for Windows-like Alt+Tab window switching.",
            installed=scanner.has_brew_cask("alt-tab") or scanner.has_path("/Applications/AltTab.app"),
            recommended=True,
            presets=["ai_dev", "desktop"],
            est_mb=30,
            command_preview=str(mac / "installers" / "install_app_alttab.sh"),
            exec_spec={"type": "script", "path": str(mac / "installers" / "install_app_alttab.sh")},
        )

        # --- Base Developer ---
        add(
            "mac_cmake",
            "CMake & Build Tools",
            "base_dev",
            "Installs cmake via Homebrew (clang/Xcode CLI tools are already installed by Homebrew bootstrap).",
            installed=scanner.has_cmd("cmake") or scanner.has_brew_formula("cmake"),
            recommended=True,
            presets=["ai_dev"],
            est_mb=60,
            command_preview=f"{brew} install --formula cmake",
            exec_spec=brew_formula_exec(["cmake"]),
        )

        py_vers = ["3.10", "3.11", "3.12", "3.13", "3.14"]
        py_found = [v for v in py_vers if scanner.has_brew_formula(f"python@{v}") or scanner.has_cmd(f"python{v}")]
        add(
            "mac_python",
            "Python 3.10 – 3.14 + python Shortcut",
            "base_dev",
            "Installs Python 3.10 through 3.14 + python3 via Homebrew and creates the global `python` symlink.",
            installed=len(py_found) >= 4 and scanner.has_cmd("python"),
            recommended=True,
            presets=["ai_dev"],
            est_mb=450,
            command_preview="brew install python@3.10 .. python@3.14 python3 + ln -s python3 python",
            exec_spec={"type": "mac_python_all"},
            status_detail=f"Found: {', '.join(py_found)}" if py_found else "Not installed",
        )

        add(
            "mac_git_stack",
            "Git Config (LF) + Git LFS + Git Xet + GitHub CLI",
            "base_dev",
            "Configures system LF line endings, installs git-lfs, git-xet, gh, wget, and brewed curl.",
            installed=scanner.has_cmd("git-lfs") and scanner.has_cmd("gh") and scanner.has_cmd("wget") and scanner.has_cmd("git-xet"),
            recommended=True,
            presets=["ai_dev"],
            est_mb=120,
            command_preview="brew install wget curl git-xet git-lfs gh + system git autocrlf/lfs",
            exec_spec={"type": "mac_git_stack"},
        )

        add(
            "mac_ffmpeg_tools",
            "FFmpeg, eSpeak-NG & Silver Searcher (ag)",
            "base_dev",
            "Audio/video libraries, TTS phonemizer, and ultra-fast code search.",
            installed=scanner.has_cmd("ffmpeg") and scanner.has_cmd("espeak-ng") and scanner.has_cmd("ag"),
            recommended=True,
            presets=["ai_dev"],
            est_mb=200,
            command_preview="brew install ffmpeg espeak-ng the_silver_searcher",
            exec_spec=brew_formula_exec(["ffmpeg", "espeak-ng", "the_silver_searcher"]),
        )

        # --- IDEs ---
        add(
            "mac_vscode",
            "Visual Studio Code",
            "ide",
            "Installed into /Applications for all users.",
            installed=scanner.has_brew_cask("visual-studio-code") or scanner.has_path("/Applications/Visual Studio Code.app"),
            recommended=True,
            presets=["ai_dev", "desktop"],
            est_mb=200,
            command_preview="brew install --cask visual-studio-code",
            exec_spec=brew_cask_exec("visual-studio-code", "/Applications/Visual Studio Code.app"),
        )

        add(
            "mac_vscodium",
            "VSCodium",
            "ide",
            "Telemetry-free open-source build of VS Code in /Applications.",
            installed=scanner.has_brew_cask("vscodium") or scanner.has_path("/Applications/VSCodium.app"),
            recommended=True,
            presets=["ai_dev"],
            est_mb=190,
            command_preview="brew install --cask vscodium",
            exec_spec=brew_cask_exec("vscodium", "/Applications/VSCodium.app"),
        )

        # --- Day-to-Day Common Apps ---
        mac_common = [
            ("mac_audacity", "Audacity (with FFmpeg Enabled)", "Installs FFmpeg + Audacity and links FFmpeg dylibs to /Library/Application Support/audacity/libs/.",
             (scanner.has_brew_cask("audacity") or scanner.has_path("/Applications/Audacity.app")) and scanner.has_path("/Library/Application Support/audacity/libs"),
             220, str(mac / "installers" / "install_app_audacity.sh"), {"type": "script", "path": str(mac / "installers" / "install_app_audacity.sh")}),
            ("mac_firefox", "Mozilla Firefox", "Privacy-focused web browser.",
             scanner.has_brew_cask("firefox") or scanner.has_path("/Applications/Firefox.app"),
             150, "brew install --cask firefox", brew_cask_exec("firefox", "/Applications/Firefox.app")),
            ("mac_gimp", "GIMP", "Open-source raster image editor.",
             scanner.has_brew_cask("gimp") or scanner.has_path("/Applications/GIMP.app"),
             350, "brew install --cask gimp", brew_cask_exec("gimp", "/Applications/GIMP.app")),
            ("mac_krita", "Krita", "Open-source digital painting studio.",
             scanner.has_brew_cask("krita") or scanner.has_path("/Applications/krita.app"),
             280, "brew install --cask krita", brew_cask_exec("krita", "/Applications/krita.app")),
            ("mac_libreoffice", "LibreOffice", "Free open-source office suite.",
             scanner.has_brew_cask("libreoffice") or scanner.has_path("/Applications/LibreOffice.app"),
             600, "brew install --cask libreoffice", brew_cask_exec("libreoffice", "/Applications/LibreOffice.app")),
            ("mac_mpv", "mpv Media Player", "Lightweight open-source media player via Homebrew formula (stolendata-mpv cask is disabled in Homebrew).",
             scanner.has_cmd("mpv") or scanner.has_brew_formula("mpv") or scanner.has_path("/Applications/mpv.app"),
             120, "brew install --formula mpv", brew_formula_exec(["mpv"])),
            ("mac_obs", "OBS Studio", "Screen recording & streaming studio.",
             scanner.has_brew_cask("obs") or scanner.has_path("/Applications/OBS.app"),
             250, "brew install --cask obs", brew_cask_exec("obs", "/Applications/OBS.app")),
            ("mac_pinta", "Pinta", "Lightweight image editor.",
             scanner.has_brew_cask("pinta") or scanner.has_path("/Applications/Pinta.app"),
             90, "brew install --cask pinta", brew_cask_exec("pinta", "/Applications/Pinta.app")),
            ("mac_signal", "Signal Messenger", "End-to-end encrypted messaging.",
             scanner.has_brew_cask("signal") or scanner.has_path("/Applications/Signal.app"),
             180, "brew install --cask signal", brew_cask_exec("signal", "/Applications/Signal.app")),
            ("mac_teamviewer", "TeamViewer", "Remote desktop access.",
             scanner.has_brew_cask("teamviewer") or scanner.has_path("/Applications/TeamViewer.app"),
             150, "brew install --cask teamviewer", brew_cask_exec("teamviewer", "/Applications/TeamViewer.app")),
            ("mac_veracrypt", "VeraCrypt (FUSE-T, Kext-less)", "Disk & container encryption via FUSE-T (no Recovery Mode security changes required).",
             scanner.has_brew_cask("veracrypt-fuse-t") or scanner.has_brew_cask("veracrypt") or scanner.has_path("/Applications/VeraCrypt.app"),
             60, "brew install --cask veracrypt-fuse-t", {"type": "mac_veracrypt"}),
            ("mac_vlc", "VLC Media Player", "Universal media player.",
             scanner.has_brew_cask("vlc") or scanner.has_path("/Applications/VLC.app"),
             100, "brew install --cask vlc", brew_cask_exec("vlc", "/Applications/VLC.app")),
            ("mac_kate", "Kate Text Editor", "Multi-document text editor by KDE.",
             scanner.has_brew_cask("kate") or scanner.has_path("/Applications/kate.app"),
             120, "brew install --cask kate", brew_cask_exec("kate", "/Applications/kate.app")),
        ]
        for cid, cname, cdesc, cinst, cmb, cprev, cexec in mac_common:
            add(cid, cname, "day_to_day", cdesc, cinst, True, ["ai_dev", "desktop"], cmb, cprev, cexec)

    return items


def _detect_mac_pref_all_users(domain: str, key: str, expected_values: set[str], check_global: bool = False) -> tuple[bool, str]:
    """Non-blocking macOS preference check across global defaults and local users (never prompts for password)."""
    if OS_KEY != "macos":
        return False, ""
    expected_lower = {v.lower() for v in expected_values}
    curr_user = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
    missing: list[str] = []
    checked = 0

    can_sudo_silent = MAC_SUDO.is_cached() or (os.geteuid() == 0)
    if not can_sudo_silent:
        rc_sn, _, _ = run_quick(["/usr/bin/sudo", "-n", "true"], timeout=3)
        can_sudo_silent = (rc_sn == 0)

    if check_global:
        rc_g, out_g, _ = run_quick(["defaults", "read", "/Library/Preferences/.GlobalPreferences", key], timeout=4)
        # Fallback: `sudo defaults write /Library/Preferences/.GlobalPreferences` historically created 0600 root-only plists
        if (rc_g != 0 or not out_g.strip()) and can_sudo_silent:
            g_cmd = (
                ["defaults", "read", "/Library/Preferences/.GlobalPreferences", key]
                if os.geteuid() == 0
                else (["sudo", "defaults", "read", "/Library/Preferences/.GlobalPreferences", key] if MAC_SUDO.is_cached() else ["/usr/bin/sudo", "-n", "defaults", "read", "/Library/Preferences/.GlobalPreferences", key])
            )
            rc_g, out_g, _ = run_quick(g_cmd, timeout=4)
        checked += 1
        if rc_g != 0 or out_g.strip().lower() not in expected_lower:
            missing.append("system default")

    # Always check current user directly (no sudo needed)
    if curr_user:
        rc_c, out_c, _ = run_quick(["defaults", "read", domain, key], timeout=4)
        checked += 1
        if rc_c != 0 or out_c.strip().lower() not in expected_lower:
            missing.append(curr_user)

    # Check other local users non-interactively (only using cached askpass or passwordless sudo -n)
    rc_u, out_u, _ = run_quick(["dscl", ".", "list", "/Users", "UniqueID"], timeout=5)
    other_users: list[str] = []
    if rc_u == 0 and out_u:
        for line in out_u.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1].isdigit():
                uname, uid = parts[0], int(parts[1])
                if uid >= 501 and uname != "nobody" and not uname.startswith("_") and uname != curr_user:
                    other_users.append(uname)

    if can_sudo_silent:
        for uname in other_users:
            checked += 1
            plist_name = ".GlobalPreferences" if domain in ("NSGlobalDomain", "-g") else domain
            plist_path = f"/Users/{uname}/Library/Preferences/{plist_name}"
            cmd = (
                ["defaults", "read", plist_path, key]
                if os.geteuid() == 0
                else (["sudo", "defaults", "read", plist_path, key] if MAC_SUDO.is_cached() else ["/usr/bin/sudo", "-n", "defaults", "read", plist_path, key])
            )
            rc_o, out_o, _ = run_quick(cmd, timeout=4)
            if rc_o != 0 or out_o.strip().lower() not in expected_lower:
                missing.append(uname)

    if checked == 0:
        return False, "Not enabled"
    if not missing:
        return True, "Enabled for all users" if other_users and can_sudo_silent else "Enabled"
    if len(missing) == checked:
        return False, "Not enabled"
    return False, f"Missing for: {', '.join(missing)}"


def get_os_tweaks_catalog(sys_info: dict, scanner: InstalledScanner) -> list[dict]:
    """OS-specific tweaks set system-wide by default, with per-user override support (inherit/enable/disable)."""
    tweaks: list[dict] = []
    if OS_KEY == "windows":
        nav_all = scanner.check_windows_reg_dword(
            r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "NavPaneShowAllFolders", 1
        )
        expand_cur = scanner.check_windows_reg_dword(
            r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "NavPaneExpandToCurrentFolder", 1
        )
        show_ext = scanner.check_windows_reg_dword(
            r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "HideFileExt", 0
        )
        show_hidden = scanner.check_windows_reg_dword(
            r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "Hidden", 1
        )
        tweaks.extend([
            {
                "id": "win_explorer_nav_pane",
                "name": "Explorer Tree View (Navigation Pane) Always On",
                "description": "Keeps the File Explorer left navigation tree always visible and shows all folders (PageSpaceControlSizer + NavPaneShowAllFolders).",
                "default_enabled": True,
                "current_state": nav_all,
                "supports_user_override": True,
            },
            {
                "id": "win_explorer_expand_folder",
                "name": "Explorer Tree View Follows Open Folder",
                "description": "Automatically expands the left navigation tree to follow whichever folder you open (NavPaneExpandToCurrentFolder = 1).",
                "default_enabled": True,
                "current_state": expand_cur,
                "supports_user_override": True,
            },
            {
                "id": "win_show_file_ext",
                "name": "Show File Extensions (File Suffix View)",
                "description": "Always shows file extensions like .txt, .py, .exe in File Explorer (HideFileExt = 0).",
                "default_enabled": True,
                "current_state": show_ext,
                "supports_user_override": True,
            },
            {
                "id": "win_show_hidden_files",
                "name": "Show Hidden Files & Folders",
                "description": "Displays hidden files and folders in File Explorer (Hidden = 1).",
                "default_enabled": False,
                "current_state": show_hidden,
                "supports_user_override": True,
            },
            {
                "id": "os_dark_mode",
                "name": "Dark Mode by Default",
                "description": "Enables Windows Dark Mode for apps and system UI (AppsUseLightTheme = 0, SystemUsesLightTheme = 0).",
                "default_enabled": True,
                "current_state": scanner.check_windows_reg_dword(r"HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "AppsUseLightTheme", 0),
                "supports_user_override": True,
            },
            {
                "id": "win_classic_context_menu",
                "name": "Windows 11 Classic Full Right-Click Menu & No Start Ads",
                "description": "Restores the full classic Explorer context menu and disables Start Menu tips/recommendations.",
                "default_enabled": True,
                "current_state": run_quick(["reg", "query", r"HKCU\Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}\InprocServer32"], timeout=4)[0] == 0,
                "supports_user_override": True,
            },
            {
                "id": "default_browser_firefox",
                "name": "Set Firefox as Default Browser",
                "description": "Registers Firefox as default browser when installed (reduces Edge prompts).",
                "default_enabled": False,
                "current_state": False,
                "supports_user_override": False,
            },
        ])
    elif OS_KEY == "linux":
        switcher_ok = Path("/etc/dconf/db/local.d/00-windows-alt-tab").exists() or Path("/etc/xdg/kwinrc").exists()
        tweaks.append({
            "id": "lin_win_switcher",
            "name": "Windows-Style Alt+Tab Task Switcher",
            "description": "Switches individual windows with Alt+Tab (GNOME switch-windows / KDE KWin thumbnail_grid). System-wide default, overridable per user.",
            "default_enabled": True,
            "current_state": switcher_ok,
            "supports_user_override": True,
        })
        tweaks.append({
            "id": "lin_filemgr_tree_view",
            "name": "File Manager Tree View Following Open Folder",
            "description": "Enables Dolphin's left Folders tree panel + expandable details tree (KDE) and Nautilus expandable tree list view (GNOME), overridable per user.",
            "default_enabled": True,
            "current_state": Path("/etc/dconf/db/local.d/01-nautilus-treeview").exists() or Path("/etc/skel/.config/dolphinrc").exists(),
            "supports_user_override": True,
        })
        tweaks.append({
            "id": "os_dark_mode",
            "name": "Dark Mode by Default",
            "description": "Enables Breeze Dark (KDE) / prefer-dark (GNOME) globally, overridable per user.",
            "default_enabled": True,
            "current_state": Path("/etc/dconf/db/local.d/02-dark-mode").exists(),
            "supports_user_override": True,
        })
        tweaks.append({
            "id": "default_browser_firefox",
            "name": "Set Firefox as Default Browser",
            "description": "Sets Firefox as default web browser via xdg-settings & update-alternatives.",
            "default_enabled": False,
            "current_state": False,
            "supports_user_override": False,
        })
        if "kde" in sys_info.get("desktop", "").lower() or shutil.which("kwriteconfig6") or shutil.which("kwriteconfig5"):
            tweaks.append({
                "id": "lin_kde_autohide",
                "name": "KDE Plasma Auto-Hide Taskbar",
                "description": "Sets the KDE Plasma taskbar panel to auto-hide (applies per user).",
                "default_enabled": False,
                "current_state": False,
                "supports_user_override": True,
            })
    elif OS_KEY == "macos":
        sc_ok, sc_detail = _detect_mac_pref_all_users("NSGlobalDomain", "com.apple.swipescrolldirection", {"0", "false"}, check_global=True)
        mb_ok, mb_detail = _detect_mac_pref_all_users("NSGlobalDomain", "_HIHideMenuBar", {"1", "true"}, check_global=True)
        fv_ok, fv_detail = _detect_mac_pref_all_users("com.apple.finder", "FXPreferredViewStyle", {"nlsv"}, check_global=False)
        pb_ok, _ = _detect_mac_pref_all_users("com.apple.finder", "ShowPathbar", {"1", "true"}, check_global=False)
        ext_ok, _ = _detect_mac_pref_all_users("NSGlobalDomain", "AppleShowAllExtensions", {"1", "true"}, check_global=False)
        finder_ok = fv_ok and pb_ok and ext_ok
        finder_detail = fv_detail if not fv_ok else ("Enabled" if finder_ok else "Partial (Path Bar or Extensions off)")
        dm_ok, dm_detail = _detect_mac_pref_all_users("NSGlobalDomain", "AppleInterfaceStyle", {"dark"}, check_global=False)
        kr_ok, kr_detail = _detect_mac_pref_all_users("NSGlobalDomain", "KeyRepeat", {"1", "2"}, check_global=False)
        pah_ok, _ = _detect_mac_pref_all_users("NSGlobalDomain", "ApplePressAndHoldEnabled", {"0", "false"}, check_global=False)
        kb_ok = kr_ok and pah_ok
        kb_detail = kr_detail if not kr_ok else ("Enabled" if kb_ok else "Partial (Press-and-Hold still on)")
        alttab_app_ok = Path("/Applications/AltTab.app").is_dir()
        at_pref_ok, at_pref_detail = _detect_mac_pref_all_users(
            "com.lwouis.alt-tab-macos", "settingsWindowShownOnFirstLaunch", {"true", "1"}, check_global=False
        )
        at_la_missing: list[str] = []
        if alttab_app_ok:
            curr_u = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
            if curr_u and not Path(f"/Users/{curr_u}/Library/LaunchAgents/com.lwouis.alt-tab-macos.plist").is_file():
                at_la_missing.append(curr_u)
            can_sudo_silent = MAC_SUDO.is_cached() or (os.geteuid() == 0)
            if can_sudo_silent:
                rc_u, out_u, _ = run_quick(["dscl", ".", "list", "/Users", "UniqueID"], timeout=5)
                if rc_u == 0 and out_u:
                    for line in out_u.splitlines():
                        parts = line.split()
                        if len(parts) == 2 and parts[1].isdigit():
                            uname, uid = parts[0], int(parts[1])
                            if uid >= 501 and uname != "nobody" and not uname.startswith("_") and uname != curr_u:
                                la_p = f"/Users/{uname}/Library/LaunchAgents/com.lwouis.alt-tab-macos.plist"
                                cmd = ["test", "-f", la_p] if os.geteuid() == 0 else ["sudo", "test", "-f", la_p]
                                rc_la, _, _ = run_quick(cmd, timeout=4)
                                if rc_la != 0:
                                    at_la_missing.append(uname)
        alttab_ok = alttab_app_ok and at_pref_ok and not at_la_missing
        if not alttab_app_ok:
            alttab_detail = "Not installed"
        elif alttab_ok:
            alttab_detail = "Pre-configured (all users)"
        elif at_la_missing:
            alttab_detail = f"Auto-start missing for: {', '.join(at_la_missing[:3])}"
        else:
            alttab_detail = at_pref_detail or "Needs pre-configuration"
        tweaks.extend([
            {
                "id": "mac_win_switcher",
                "name": "Windows-Style Alt+Tab Switcher (Pre-configured)",
                "description": "Installs & pre-configures AltTab for all users: auto-start at login, skips first-launch setup wizard, strips Gatekeeper quarantine, and starts immediately.",
                "default_enabled": True,
                "current_state": alttab_ok,
                "status_detail": alttab_detail,
                "supports_user_override": False,
            },
            {
                "id": "mac_scroll_windows",
                "name": "Windows-Style Mouse Scroll Direction",
                "description": "Disables macOS 'Natural' scrolling globally and for every local user (overridable per user).",
                "default_enabled": True,
                "current_state": sc_ok,
                "status_detail": sc_detail,
                "supports_user_override": True,
            },
            {
                "id": "mac_autohide_menubar",
                "name": "Auto-Hide Top Menu Bar",
                "description": "Automatically hides the top menu bar on desktop & full screen globally and for every local user (overridable per user).",
                "default_enabled": True,
                "current_state": mb_ok,
                "status_detail": mb_detail,
                "supports_user_override": True,
            },
            {
                "id": "mac_finder_tree_view",
                "name": "Finder Expandable List View, Path Bar & File Extensions",
                "description": "macOS Finder has no Explorer-style sidebar folder tree; sets default Expandable List View (▶ subfolder arrows), Folders-on-Top sorting, Path Bar, Status Bar, Sidebar & file extensions (overridable per user).",
                "default_enabled": True,
                "current_state": finder_ok,
                "status_detail": finder_detail,
                "supports_user_override": True,
            },
            {
                "id": "os_dark_mode",
                "name": "Dark Mode by Default",
                "description": "Enables macOS Dark Appearance globally and for all local users (AppleInterfaceStyle = Dark), overridable per user.",
                "default_enabled": True,
                "current_state": dm_ok,
                "status_detail": dm_detail,
                "supports_user_override": True,
            },
            {
                "id": "mac_fast_keyboard",
                "name": "Fast Key Repeat & Disable Smart Quotes / Dashes",
                "description": "Makes cursor/delete repeat snappy like Windows/Linux and disables press-and-hold & auto-smart quotes/dashes for coding.",
                "default_enabled": True,
                "current_state": kb_ok,
                "status_detail": kb_detail,
                "supports_user_override": True,
            },
            {
                "id": "default_browser_firefox",
                "name": "Set Firefox as Default Browser",
                "description": "Requests Firefox as default browser when installed.",
                "default_enabled": False,
                "current_state": False,
                "supports_user_override": False,
            },
        ])
    return tweaks


_MAC_DOCK_CLUTTER_BASENAMES = {
    "messages.app", "mail.app", "maps.app", "photos.app", "facetime.app", "phone.app",
    "calendar.app", "contacts.app", "reminders.app", "notes.app", "tv.app", "music.app",
    "podcasts.app", "news.app", "freeform.app", "games.app", "app store.app",
    "iphone mirroring.app", "keynote.app", "keynote creator studio.app",
    "numbers.app", "numbers creator studio.app", "pages.app", "pages creator studio.app",
}


def _mac_dock_url_to_path(raw: str) -> str:
    if not raw:
        return ""
    s = raw.strip()
    if s.startswith("file://"):
        s = urllib.parse.unquote(urllib.parse.urlparse(s).path)
    return s.rstrip("/")


def _read_mac_dock_apps(plist_path: Path) -> list[dict]:
    items: list[dict] = []
    if not plist_path.is_file():
        return items
    try:
        with plist_path.open("rb") as f:
            data = plistlib.load(f)
    except Exception:
        return items
    for entry in data.get("persistent-apps") or []:
        if not isinstance(entry, dict):
            continue
        td = entry.get("tile-data") or {}
        fd = td.get("file-data") or {}
        raw_url = fd.get("_CFURLString") or ""
        app_path = _mac_dock_url_to_path(raw_url)
        if not app_path:
            continue
        base = os.path.basename(app_path)
        label = (td.get("file-label") or "").strip() or (base[:-4] if base.lower().endswith(".app") else base)
        items.append({
            "id": base,
            "name": label,
            "path": app_path,
            "bundle_id": (td.get("bundle-identifier") or "").strip(),
        })
    return items


def inspect_dock_state(catalog: list[dict]) -> dict:
    """Inspect current & OS-default Dock / Taskbar items and build unified removable & addable lists."""
    if OS_KEY == "macos":
        admin_user = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
        home = Path(f"/Users/{admin_user}") if admin_user and admin_user != "root" else Path.home()
        cur_apps = _read_mac_dock_apps(home / "Library" / "Preferences" / "com.apple.dock.plist")
        def_apps = _read_mac_dock_apps(Path("/System/Library/CoreServices/Dock.app/Contents/Resources/default.plist"))

        cur_keys = {a["id"].lower() for a in cur_apps}
        def_keys = {a["id"].lower() for a in def_apps}

        removable: list[dict] = []
        seen_rem: set[str] = set()
        for src in (cur_apps, def_apps):
            for a in src:
                k = a["id"].lower()
                if k in seen_rem:
                    continue
                seen_rem.add(k)
                removable.append({
                    "id": a["id"],
                    "name": a["name"],
                    "path": a["path"],
                    "in_current_dock": k in cur_keys,
                    "is_default": k in def_keys,
                    "is_bloat": k in _MAC_DOCK_CLUTTER_BASENAMES,
                })

        addable: list[dict] = []
        seen_add_bases: set[str] = set()

        # 1. Terminal first (consolidated from OS Tweaks)
        term_path = "/System/Applications/Utilities/Terminal.app"
        term_base = "terminal.app"
        seen_add_bases.add(term_base)
        addable.append({
            "id": "__terminal__",
            "kind": "terminal",
            "name": "Terminal",
            "path": term_path,
            "installed": os.path.exists(term_path),
            "in_current_dock": term_base in cur_keys,
            "recommended": True,
        })

        # 2. Catalog pinnable apps (Firefox, VS Code, GIMP, etc.)
        for item in catalog:
            pid = item["id"]
            mac_app = (APP_PIN_TARGETS.get(pid) or {}).get("mac_app")
            if not mac_app:
                continue
            base = os.path.basename(mac_app).lower()
            seen_add_bases.add(base)
            addable.append({
                "id": pid,
                "kind": "catalog",
                "name": item["name"],
                "path": mac_app,
                "installed": bool(item.get("installed")),
                "in_current_dock": base in cur_keys,
                "recommended": pid in ("mac_firefox", "mac_vscode"),
            })

        # 3. Other installed /Applications/*.app + Activity Monitor
        extra_paths: list[Path] = []
        apps_dir = Path("/Applications")
        if apps_dir.is_dir():
            try:
                for p in sorted(apps_dir.iterdir(), key=lambda x: x.name.lower()):
                    if p.suffix.lower() == ".app" and p.is_dir():
                        extra_paths.append(p)
            except OSError:
                pass
        act_mon = Path("/System/Applications/Utilities/Activity Monitor.app")
        if act_mon.exists():
            extra_paths.append(act_mon)

        for p in extra_paths:
            base = p.name.lower()
            if base in seen_add_bases:
                continue
            seen_add_bases.add(base)
            addable.append({
                "id": f"app:{p}",
                "kind": "installed_app",
                "name": p.stem,
                "path": str(p),
                "installed": True,
                "in_current_dock": base in cur_keys,
                "recommended": False,
            })

        return {
            "supported": True,
            "label": "Dock",
            "os": "macos",
            "removable_items": removable,
            "addable_items": addable,
            "supports_replace_defaults": False,
        }

    if OS_KEY == "linux":
        admin_user = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
        cur_favs: list[str] = []
        if shutil.which("gsettings") and admin_user and admin_user != "root":
            rc, out, _ = run_quick(["sudo", "-H", "-u", admin_user, "gsettings", "get", "org.gnome.shell", "favorite-apps"], timeout=5)
            if rc == 0 and out:
                cur_favs = re.findall(r"'([^']+)'", out)
        default_lin = [
            ("firefox.desktop", "Firefox", False),
            ("thunderbird.desktop", "Thunderbird", True),
            ("org.gnome.Nautilus.desktop", "Files", False),
            ("org.gnome.Rhythmbox3.desktop", "Rhythmbox", True),
            ("libreoffice-writer.desktop", "LibreOffice Writer", False),
            ("snap-store_ubuntu-software.desktop", "Ubuntu Software (Snap)", True),
            ("yelp.desktop", "Help", True),
        ]
        cur_set = set(cur_favs)
        removable_lin: list[dict] = []
        seen_lin: set[str] = set()
        for did in cur_favs:
            if did in seen_lin:
                continue
            seen_lin.add(did)
            pretty = did.replace(".desktop", "").split(".")[-1].replace("-", " ").title()
            removable_lin.append({
                "id": did,
                "name": pretty,
                "path": did,
                "in_current_dock": True,
                "is_default": any(x[0] == did for x in default_lin),
                "is_bloat": any(x[0] == did and x[2] for x in default_lin),
            })
        for did, pretty, bloat in default_lin:
            if did in seen_lin:
                continue
            seen_lin.add(did)
            removable_lin.append({
                "id": did,
                "name": pretty,
                "path": did,
                "in_current_dock": did in cur_set,
                "is_default": True,
                "is_bloat": bloat,
            })

        addable_lin: list[dict] = [{
            "id": "__terminal__",
            "kind": "terminal",
            "name": "Terminal (Konsole / GNOME Terminal)",
            "path": "terminal",
            "installed": True,
            "in_current_dock": any(t in cur_set for t in ("org.kde.konsole.desktop", "org.gnome.Terminal.desktop", "org.gnome.Console.desktop")),
            "recommended": True,
        }]
        for item in catalog:
            pid = item["id"]
            cands = (APP_PIN_TARGETS.get(pid) or {}).get("desktop") or []
            if not cands:
                continue
            addable_lin.append({
                "id": pid,
                "kind": "catalog",
                "name": item["name"],
                "path": cands[0],
                "installed": bool(item.get("installed")),
                "in_current_dock": any(c in cur_set for c in cands),
                "recommended": pid in ("lin_firefox", "lin_vscode"),
            })
        return {
            "supported": True,
            "label": "Taskbar / Dock",
            "os": "linux",
            "removable_items": removable_lin,
            "addable_items": addable_lin,
            "supports_replace_defaults": False,
        }

    # Windows
    addable_win: list[dict] = [{
        "id": "__terminal__",
        "kind": "terminal",
        "name": "Windows Terminal & Command Prompt",
        "path": "Microsoft.WindowsTerminal",
        "installed": True,
        "in_current_dock": Path(r"C:\Users\Default\AppData\Local\Microsoft\Windows\Shell\LayoutModification.xml").exists(),
        "recommended": True,
    }]
    for item in catalog:
        pid = item["id"]
        cands = (APP_PIN_TARGETS.get(pid) or {}).get("win_lnk") or []
        if not cands:
            continue
        addable_win.append({
            "id": pid,
            "kind": "catalog",
            "name": item["name"],
            "path": cands[0],
            "installed": bool(item.get("installed")),
            "in_current_dock": False,
            "recommended": pid in ("win_firefox", "win_vscode"),
        })
    return {
        "supported": True,
        "label": "Taskbar",
        "os": "windows",
        "removable_items": [],
        "addable_items": addable_win,
        "supports_replace_defaults": True,
    }


def get_user_privacy_catalog() -> list[dict]:
    """OS-specific privacy & first-login onboarding options that can be disabled/skipped per user."""
    if OS_KEY == "windows":
        return [
            {
                "id": "win_skip_oobe_privacy",
                "name": "Skip First-Login Privacy & Welcome Wizard",
                "description": "Bypasses Windows first-login OOBE privacy prompts (DisablePrivacyExperience=1) and disables 'Let's finish setting up' / Welcome Experience.",
                "default_disabled": True,
            },
            {
                "id": "win_disable_ads_telemetry",
                "name": "Disable Advertising ID, Tailored Experiences & Feedback",
                "description": "Turns off Windows Advertising ID, tailored diagnostic ads, feedback popups, and minimizes telemetry (AllowTelemetry=0).",
                "default_disabled": True,
            },
            {
                "id": "win_disable_location",
                "name": "Disable Location Services",
                "description": "Sets location consent to Deny so Windows and apps cannot track device location.",
                "default_disabled": True,
            },
            {
                "id": "win_disable_speech_inking",
                "name": "Disable Online Speech, Inking & Typing Personalization",
                "description": "Stops cloud speech recognition and implicit typing/inking dictionary harvesting.",
                "default_disabled": True,
            },
            {
                "id": "win_disable_activity_tracking",
                "name": "Disable App Launch Tracking & Activity History",
                "description": "Disables Start_TrackProgs and Windows Activity History / Timeline upload.",
                "default_disabled": True,
            },
        ]
    if OS_KEY == "macos":
        return [
            {
                "id": "mac_skip_setup_assistant",
                "name": "Skip Setup Assistant & MiniBuddy (Apple ID / Age / Liquid Glass)",
                "description": "Marks Setup Assistant panes completed for this user so login lands directly on the desktop.",
                "default_disabled": True,
            },
            {
                "id": "mac_disable_siri",
                "name": "Disable Siri & Ask Siri Suggestions",
                "description": "Disables Siri assistant, menu bar icon, and Siri voice trigger for this user.",
                "default_disabled": True,
            },
            {
                "id": "mac_disable_analytics_ads",
                "name": "Disable Personalized Ads & Diagnostics Prompts",
                "description": "Disables Apple Personalized Advertising (AdLib) and crash/diagnostics upload prompts.",
                "default_disabled": True,
            },
            {
                "id": "mac_disable_intelligence_spotlight",
                "name": "Disable Apple Intelligence Auto-Opt-In & Spotlight Suggestions",
                "description": "Disables cloud Siri/Spotlight web lookup and Apple Intelligence automatic opt-in.",
                "default_disabled": True,
            },
            {
                "id": "mac_disable_screentime",
                "name": "Disable Screen Time Tracking",
                "description": "Marks Screen Time setup skipped and disables Screen Time tracking prompts.",
                "default_disabled": True,
            },
        ]
    return [
        {
            "id": "lin_skip_welcome_tour",
            "name": "Skip First-Login Welcome Wizard / Initial Setup",
            "description": "Marks GNOME Initial Setup / Welcome Tour completed so login lands straight on the desktop.",
            "default_disabled": True,
        },
        {
            "id": "lin_disable_telemetry",
            "name": "Disable Telemetry, Crash Reports & Usage Stats",
            "description": "Opts out of Ubuntu Report, KDE User Feedback (level 0), and GNOME technical problem/usage reporting.",
            "default_disabled": True,
        },
        {
            "id": "lin_disable_location_recent",
            "name": "Disable Location Services & Recent Files Tracking",
            "description": "Turns off GNOME Location Services and recent-file history tracking.",
            "default_disabled": True,
        },
    ]


def get_user_tasks_catalog(sys_info: dict) -> list[dict]:
    """Per-user selectable scripts shown under each user card (OS tweaks & wallpaper have dedicated controls)."""
    tasks = [
        {
            "id": "user_dev_install",
            "name": "Developer User Setup (AI CLIs, IDE Extensions & Git Xet)",
            "description": "Installs per-user AI coding CLIs (Claude Code, OpenCode, Antigravity CLI / agy), Python/Mermaid/TOML/Git-Graph/Docker/VersionLens extensions for VS Code & VSCodium, and configures git-xet.",
            "recommended": True,
            "kind": "dev",
        }
    ]
    if OS_KEY == "windows":
        tasks.append({
            "id": "win_user_debloat",
            "name": "Windows Account Debloat (winuser_account_debloat.bat)",
            "description": "Removes per-user Windows bloatware (OneDrive, Teams, Copilot, Xbox/GameBar, Bing, Clipchamp, etc.) and disables GameDVR prompts.",
            "recommended": True,
            "kind": "setting",
        })
    return tasks


# ---------------------------------------------------------------------------
# Local User Listing, Creation, Account Editing & Deletion
# ---------------------------------------------------------------------------

def list_local_users() -> list[dict]:
    users: list[dict] = []
    current = (os.environ.get("SUDO_USER") or os.environ.get("USER") or os.environ.get("USERNAME") or "").lower()

    if OS_KEY == "windows":
        ps = r"""
$adminSid = 'S-1-5-32-544'
$adminGroup = (New-Object System.Security.Principal.SecurityIdentifier($adminSid)).Translate([System.Security.Principal.NTAccount]).Value.Split('\')[-1]
$admins = @()
try { $admins = (Get-LocalGroupMember -Group $adminGroup -ErrorAction SilentlyContinue | ForEach-Object { $_.Name.Split('\')[-1].ToLower() }) } catch {}
$profiles = @{}
try {
    Get-CimInstance Win32_UserProfile | ForEach-Object {
        if ($_.SID -and $_.LocalPath) { $profiles[$_.SID] = $_.LocalPath }
    }
} catch {}
$skip = @('Administrator','Guest','DefaultAccount','WDAGUtilityAccount')
$result = Get-LocalUser | Where-Object { $_.Enabled -and ($skip -notcontains $_.Name) } | ForEach-Object {
    $sid = $_.SID.Value
    $profPath = if ($profiles.ContainsKey($sid)) { $profiles[$sid] } else { '' }
    [PSCustomObject]@{
        username = $_.Name
        display_name = if ($_.FullName) { $_.FullName } else { $_.Name }
        is_admin = ($admins -contains $_.Name.ToLower())
        profile_exists = ([bool]$profPath -and (Test-Path $profPath))
        home = $profPath
        sid = $sid
    }
}
$result | ConvertTo-Json -Compress
"""
        rc, out, _ = run_quick(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], timeout=12)
        if rc == 0 and out:
            try:
                parsed = json.loads(out)
                if isinstance(parsed, dict):
                    parsed = [parsed]
                for u in parsed:
                    uname = u.get("username", "")
                    is_curr = uname.lower() == current
                    av_cand = Path(r"C:\ProgramData\crossos_setup\avatars") / uname / "avatar_192.jpg"
                    users.append({
                        "username": uname,
                        "display_name": (u.get("display_name") or uname).strip(),
                        "is_admin": bool(u.get("is_admin")),
                        "is_current": is_curr,
                        "profile_exists": bool(u.get("profile_exists")),
                        "home": u.get("home") or "",
                        "sid": u.get("sid") or "",
                        "avatar_path": str(av_cand) if av_cand.is_file() else "",
                        "execution_mode": "Immediate" if is_curr else "First Login",
                        "protected": is_curr or uname.lower() in ("administrator", "guest", "defaultaccount", "wdagutilityaccount"),
                    })
            except Exception:
                pass

    elif OS_KEY == "linux":
        admin_members: set[str] = set()
        for grp in ("sudo", "wheel", "admin"):
            rc, out, _ = run_quick(["getent", "group", grp])
            if rc == 0 and out:
                parts = out.split(":")
                if len(parts) >= 4 and parts[3]:
                    admin_members.update(m.strip() for m in parts[3].split(",") if m.strip())
        try:
            for line in Path("/etc/passwd").read_text(encoding="utf-8", errors="replace").splitlines():
                parts = line.split(":")
                if len(parts) < 7:
                    continue
                uname, _, uid_s, _, gecos, home, shell = parts[:7]
                uid = int(uid_s)
                if uid >= 1000 and uname != "nobody" and not shell.endswith("nologin") and not shell.endswith("false"):
                    is_curr = uname.lower() == current
                    shown = gecos.split(",")[0].strip() if gecos else ""
                    av_path = ""
                    for cand in (Path(f"/var/lib/AccountsService/icons/{uname}"), Path(home) / ".face"):
                        if cand.is_file():
                            av_path = str(cand)
                            break
                    users.append({
                        "username": uname,
                        "display_name": shown or uname,
                        "is_admin": uname in admin_members,
                        "is_current": is_curr,
                        "profile_exists": Path(home).is_dir(),
                        "home": home,
                        "avatar_path": av_path,
                        "execution_mode": "Immediate",
                        "protected": is_curr or uid < 1000,
                    })
        except Exception:
            pass

    elif OS_KEY == "macos":
        rc, out, _ = run_quick(["dscl", ".", "list", "/Users", "UniqueID"])
        admin_rc, admin_out, _ = run_quick(["dscl", ".", "-read", "/Groups/admin", "GroupMembership"])
        admin_members = set(admin_out.split()) if admin_rc == 0 else set()
        if rc == 0:
            for line in out.splitlines():
                parts = line.split()
                if len(parts) != 2:
                    continue
                uname, uid_s = parts
                try:
                    uid = int(uid_s)
                except ValueError:
                    continue
                if uid >= 501 and not uname.startswith("_") and uname != "nobody":
                    rc_h, out_h, _ = run_quick(["dscl", ".", "-read", f"/Users/{uname}", "NFSHomeDirectory"])
                    home = out_h.split()[-1] if rc_h == 0 and out_h else f"/Users/{uname}"
                    rc_rn, out_rn, _ = run_quick(["dscl", ".", "-read", f"/Users/{uname}", "RealName"])
                    shown = uname
                    if rc_rn == 0 and out_rn:
                        rn_lines = [l.strip() for l in out_rn.splitlines() if l.strip()]
                        if len(rn_lines) >= 2:
                            shown = rn_lines[1]
                        elif rn_lines and ":" in rn_lines[0]:
                            cand = rn_lines[0].split(":", 1)[1].strip()
                            if cand:
                                shown = cand
                    is_curr = uname.lower() == current
                    av_path = ""
                    shared_av = Path(f"/Users/Shared/crossos_avatars/{uname}.jpg")
                    if shared_av.is_file():
                        av_path = str(shared_av)
                    else:
                        rc_pic, out_pic, _ = run_quick(["dscl", ".", "-read", f"/Users/{uname}", "Picture"], timeout=3)
                        if rc_pic == 0 and out_pic:
                            for pl in out_pic.splitlines():
                                p_cand = pl.split(":", 1)[-1].strip() if ":" in pl else pl.strip()
                                if p_cand.startswith("/") and os.path.isfile(p_cand) and Path(p_cand).suffix.lower() in IMAGE_EXTS:
                                    av_path = p_cand
                                    break
                    users.append({
                        "username": uname,
                        "display_name": shown or uname,
                        "is_admin": uname in admin_members,
                        "is_current": is_curr,
                        "profile_exists": Path(home).is_dir(),
                        "home": home,
                        "avatar_path": av_path,
                        "execution_mode": "Immediate",
                        "protected": is_curr or uid < 501,
                    })

    return users


def create_user_now(username: str, password: str, display_name: str = "") -> tuple[bool, str]:
    username = username.strip()
    display_name = display_name.strip()
    if not username or not password:
        return False, "Username and password are required."
    if OS_KEY == "windows":
        if not re.match(r"^[A-Za-z0-9._-]{1,20}$", username):
            return False, "Windows usernames must be 1–20 alphanumeric/._- characters."
        script = REPO_ROOT / "win" / "admin_manage_user.bat"
        rc, out, err = run_quick(["cmd", "/c", str(script), "create", username, password], timeout=180)
        if rc == 0 and display_name and display_name != username:
            set_user_display_name(username, display_name)
        return rc == 0, (out + "\n" + err).strip()
    elif OS_KEY == "linux":
        if not re.match(r"^[a-z_][a-z0-9_-]{0,31}$", username):
            return False, "Linux usernames must match ^[a-z_][a-z0-9_-]{0,31}$."
        script = REPO_ROOT / "lin" / "admin_manage_user.sh"
        rc, out, err = run_quick(["bash", str(script), "create", username, password], timeout=60)
        if rc == 0 and display_name and display_name != username:
            set_user_display_name(username, display_name)
        return rc == 0, (out + "\n" + err).strip()
    else:
        if not re.match(r"^[a-z_][a-z0-9_-]{0,31}$", username):
            return False, "macOS usernames must match ^[a-z_][a-z0-9_-]{0,31}$."
        script = REPO_ROOT / "mac" / "admin_manage_user.sh"
        rc, out, err = run_quick(["bash", str(script), "create", username, password], timeout=60)
        if rc == 0 and display_name and display_name != username:
            set_user_display_name(username, display_name)
        return rc == 0, (out + "\n" + err).strip()


def set_user_display_name(username: str, display_name: str) -> tuple[bool, str]:
    username = username.strip()
    display_name = display_name.strip()
    if not username or not display_name:
        return False, "Username and shown name are required."
    if any(c in display_name for c in ("\n", "\r", ":", "\x00")):
        return False, "Display name contains disallowed characters."
    if OS_KEY == "windows":
        env = os.environ.copy()
        env["CROSSOS_U"] = username
        env["CROSSOS_DN"] = display_name
        rc, out, err = run_quick(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
             "Set-LocalUser -Name $env:CROSSOS_U -FullName $env:CROSSOS_DN -ErrorAction Stop"],
            timeout=15, env=env,
        )
        return rc == 0, (out or err or f"Updated shown name for '{username}' to '{display_name}'.")
    elif OS_KEY == "linux":
        rc, out, err = run_quick(["usermod", "-c", display_name, username], timeout=15)
        return rc == 0, (out or err or f"Updated shown name for '{username}' to '{display_name}'.")
    else:
        rc, out, err = run_quick(["sudo", "dscl", ".", "-create", f"/Users/{username}", "RealName", display_name], timeout=15)
        return rc == 0, (out or err or f"Updated shown name for '{username}' to '{display_name}'.")


def set_user_password(username: str, password: str) -> tuple[bool, str]:
    username = username.strip()
    if not username or not password:
        return False, "Username and new password are required."
    if OS_KEY == "windows":
        env = os.environ.copy()
        env["CROSSOS_U"] = username
        env["CROSSOS_P"] = password
        rc, out, err = run_quick(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
             "$s = ConvertTo-SecureString $env:CROSSOS_P -AsPlainText -Force; Set-LocalUser -Name $env:CROSSOS_U -Password $s -ErrorAction Stop"],
            timeout=20, env=env,
        )
        return rc == 0, ("Password updated successfully." if rc == 0 else (err or out or "Failed to update password."))
    elif OS_KEY == "linux":
        try:
            p = subprocess.run(
                ["chpasswd"],
                input=f"{username}:{password}\n",
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=15,
            )
            return p.returncode == 0, ("Password updated successfully." if p.returncode == 0 else (p.stderr.strip() or "Failed to update password."))
        except Exception as exc:
            return False, str(exc)
    else:
        rc, out, err = run_quick(["sudo", "dscl", ".", "-passwd", f"/Users/{username}", password], timeout=20)
        return rc == 0, ("Password updated successfully." if rc == 0 else (err or out or "Failed to update password."))


def delete_user_now(username: str) -> tuple[bool, str]:
    username = username.strip()
    if not username:
        return False, "Username is required."
    if OS_KEY == "windows":
        script = REPO_ROOT / "win" / "admin_manage_user.bat"
        rc, out, err = run_quick(["cmd", "/c", str(script), "delete", username], timeout=120)
        return rc == 0, (out + "\n" + err).strip()
    elif OS_KEY == "linux":
        script = REPO_ROOT / "lin" / "admin_manage_user.sh"
        rc, out, err = run_quick(["bash", str(script), "delete", username], timeout=60)
        return rc == 0, (out + "\n" + err).strip()
    else:
        script = REPO_ROOT / "mac" / "admin_manage_user.sh"
        rc, out, err = run_quick(["bash", str(script), "delete", username], timeout=60)
        return rc == 0, (out + "\n" + err).strip()


def apply_wallpaper_immediately(username: str, wallpaper_path: str, users: list[dict]) -> tuple[bool, str]:
    """Apply (or stage for first login on Windows) a wallpaper image for a single user immediately."""
    wallpaper_path = resolve_profile_asset(wallpaper_path)
    if not wallpaper_path or not os.path.isfile(wallpaper_path):
        return False, f"Wallpaper image file not found: {wallpaper_path}"
    uinfo = next((u for u in users if u["username"] == username), None)
    if not uinfo:
        return False, f"User '{username}' not found."
    temp_runner = JobRunner()
    if OS_KEY == "windows":
        rc = temp_runner._execute_win_user_tasks(
            {
                "username": username,
                "tasks": [],
                "tweak_overrides": {},
                "wallpaper_path": wallpaper_path,
                "is_current": bool(uinfo.get("is_current")),
                "profile_exists": bool(uinfo.get("profile_exists")),
                "home": uinfo.get("home") or "",
                "sid": uinfo.get("sid") or "",
            },
            "instant_wp",
        )
        if rc == 0:
            record_applied_receipt(f"user_wallpaper:{username}", file_sha8(wallpaper_path))
        msg = "Wallpaper applied." if uinfo.get("is_current") else "Wallpaper staged (will apply on user's next login)."
        return rc == 0, msg if rc == 0 else ("\n".join(temp_runner.logs[-5:]) or "Failed to set wallpaper.")
    if OS_KEY == "linux":
        rc = temp_runner._execute_step({
            "id": "instant_wp",
            "_exec": {"type": "lin_user_wallpaper", "username": username, "home": uinfo.get("home") or f"/home/{username}", "wallpaper_path": wallpaper_path},
        })
        if rc == 0:
            record_applied_receipt(f"user_wallpaper:{username}", file_sha8(wallpaper_path))
        return rc == 0, ("Wallpaper applied." if rc == 0 else ("\n".join(temp_runner.logs[-5:]) or "Failed to set wallpaper."))
    rc = temp_runner._execute_step({
        "id": "instant_wp",
        "_exec": {"type": "mac_user_wallpaper", "username": username, "home": uinfo.get("home") or f"/Users/{username}", "wallpaper_path": wallpaper_path},
    })
    if rc == 0:
        record_applied_receipt(f"user_wallpaper:{username}", file_sha8(wallpaper_path))
    return rc == 0, ("Wallpaper applied." if rc == 0 else ("\n".join(temp_runner.logs[-5:]) or "Failed to set wallpaper."))


def sanitize_shared_folder_immediately(directory: str) -> tuple[bool, str]:
    """Configure inheritable all-user write permissions and sanitize existing contents/Git repos immediately."""
    ok_dir, norm_or_err = validate_shared_writable_dir(directory)
    if not ok_dir:
        return False, norm_or_err
    temp_runner = JobRunner()
    rc = temp_runner._execute_shared_writable_dir({"directory": norm_or_err}, "instant_shared_dir")
    if rc == 0:
        record_applied_receipt("shared_writable_dir", norm_or_err)
        return True, f"Configured & sanitized shared folder '{norm_or_err}' for all logged-in users."
    tail = "\n".join(temp_runner.logs[-6:]) if temp_runner.logs else ""
    return False, (tail or f"Failed to configure/sanitize shared folder '{norm_or_err}'.")


def apply_avatar_immediately(username: str, avatar_path: str, users: list[dict]) -> tuple[bool, str]:
    """Apply a user account picture (avatar) immediately on Windows, Linux, or macOS."""
    avatar_path = resolve_profile_asset(avatar_path)
    if not avatar_path or not os.path.isfile(avatar_path):
        return False, f"Picture file not found: {avatar_path}"
    uinfo = next((u for u in users if u["username"] == username), None)
    if not uinfo:
        return False, f"User '{username}' not found."
    temp_runner = JobRunner()
    if OS_KEY == "windows":
        rc = temp_runner._execute_win_user_avatar(username, uinfo.get("sid") or "", avatar_path, "instant_av")
        if rc == 0:
            record_applied_receipt(f"user_avatar:{username}", file_sha8(avatar_path))
        return rc == 0, ("User picture updated." if rc == 0 else ("\n".join(temp_runner.logs[-5:]) or "Failed to set user picture."))
    if OS_KEY == "linux":
        rc = temp_runner._execute_step({
            "id": "instant_av",
            "_exec": {"type": "lin_user_avatar", "username": username, "home": uinfo.get("home") or f"/home/{username}", "avatar_path": avatar_path},
        })
        if rc == 0:
            record_applied_receipt(f"user_avatar:{username}", file_sha8(avatar_path))
        return rc == 0, ("User picture updated." if rc == 0 else ("\n".join(temp_runner.logs[-5:]) or "Failed to set user picture."))
    rc = temp_runner._execute_step({
        "id": "instant_av",
        "_exec": {"type": "mac_user_avatar", "username": username, "home": uinfo.get("home") or f"/Users/{username}", "avatar_path": avatar_path},
    })
    if rc == 0:
        record_applied_receipt(f"user_avatar:{username}", file_sha8(avatar_path))
    return rc == 0, ("User picture updated." if rc == 0 else ("\n".join(temp_runner.logs[-5:]) or "Failed to set user picture."))


def apply_user_privacy_immediately(username: str, privacy_options: list[str], users: list[dict]) -> tuple[bool, str]:
    """Apply selected OS-specific privacy & first-login skip options immediately for a single user."""
    uinfo = next((u for u in users if u["username"] == username), None)
    if not uinfo:
        return False, f"User '{username}' not found."
    opts = [p for p in (privacy_options or []) if isinstance(p, str) and p.strip()]
    if not opts:
        return False, "Select at least one privacy option to apply."
    temp_runner = JobRunner()
    if OS_KEY == "windows":
        rc = temp_runner._execute_win_user_tasks(
            {
                "username": username,
                "tasks": [],
                "tweak_overrides": {},
                "privacy_options": opts,
                "avatar_path": "",
                "wallpaper_path": "",
                "git_name": "",
                "git_email": "",
                "is_current": bool(uinfo.get("is_current")),
                "profile_exists": bool(uinfo.get("profile_exists")),
                "home": uinfo.get("home") or "",
                "sid": uinfo.get("sid") or "",
            },
            "instant_priv",
        )
        if rc == 0:
            record_applied_receipt(f"user_privacy:{username}", ",".join(sorted(opts)))
        msg = (
            f"Applied {len(opts)} Windows privacy option(s) for '{username}'."
            if uinfo.get("is_current")
            else f"Applied machine OOBE skip & staged {len(opts)} Windows privacy option(s) for '{username}' (applies on login)."
        )
        return rc == 0, (msg if rc == 0 else ("\n".join(temp_runner.logs[-5:]) or "Failed to apply privacy options."))
    if OS_KEY == "linux":
        rc = temp_runner._execute_step({
            "id": "instant_priv",
            "_exec": {"type": "lin_user_privacy", "username": username, "home": uinfo.get("home") or f"/home/{username}", "privacy_options": opts},
        })
        if rc == 0:
            record_applied_receipt(f"user_privacy:{username}", ",".join(sorted(opts)))
        return rc == 0, (f"Applied {len(opts)} Linux privacy option(s) for '{username}'." if rc == 0 else ("\n".join(temp_runner.logs[-5:]) or "Failed to apply privacy options."))
    rc = temp_runner._execute_step({
        "id": "instant_priv",
        "_exec": {"type": "mac_user_privacy", "username": username, "home": uinfo.get("home") or f"/Users/{username}", "privacy_options": opts},
    })
    if rc == 0:
        record_applied_receipt(f"user_privacy:{username}", ",".join(sorted(opts)))
    return rc == 0, (f"Applied {len(opts)} macOS privacy option(s) for '{username}'." if rc == 0 else ("\n".join(temp_runner.logs[-5:]) or "Failed to apply privacy options."))


def set_user_role(username: str, make_admin: bool, users: list[dict]) -> tuple[bool, str]:
    """Promote or demote a local user between Admin and Standard User (protects current admin & system accounts)."""
    username = username.strip()
    uinfo = next((u for u in users if u["username"] == username), None)
    if not uinfo:
        return False, f"User '{username}' not found."
    if uinfo.get("protected"):
        return False, f"Refusing to change role of protected or currently active account '{username}'."
    if OS_KEY == "windows":
        env = os.environ.copy()
        env["CROSSOS_U"] = username
        action_cmd = "Add-LocalGroupMember" if make_admin else "Remove-LocalGroupMember"
        ps = (
            "$adm = (New-Object System.Security.Principal.SecurityIdentifier('S-1-5-32-544')).Translate([System.Security.Principal.NTAccount]).Value.Split('\\')[-1]; "
            f"{action_cmd} -Group $adm -Member $env:CROSSOS_U -ErrorAction Stop"
        )
        rc, out, err = run_quick(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], timeout=15, env=env)
        role_txt = "Admin" if make_admin else "Standard User"
        return rc == 0, (f"Changed '{username}' to {role_txt}." if rc == 0 else (err or out or "Failed to change role."))
    if OS_KEY == "linux":
        grp = "sudo" if run_quick(["getent", "group", "sudo"])[0] == 0 else "wheel"
        cmd = ["usermod", "-aG", grp, username] if make_admin else ["gpasswd", "-d", username, grp]
        rc, out, err = run_quick(cmd, timeout=15)
        role_txt = "Admin" if make_admin else "Standard User"
        return rc == 0, (f"Changed '{username}' to {role_txt}." if rc == 0 else (err or out or "Failed to change role."))
    # macOS
    flag = "-a" if make_admin else "-d"
    rc, out, err = run_quick(["sudo", "dseditgroup", "-o", "edit", flag, username, "-t", "user", "admin"], timeout=15)
    role_txt = "Admin" if make_admin else "Standard User"
    return rc == 0, (f"Changed '{username}' to {role_txt}." if rc == 0 else (err or out or "Failed to change role."))


def _resolve_user_home(username: str, users: list[dict]) -> Path | None:
    uinfo = next((u for u in users if u["username"] == username), None)
    if not uinfo:
        return None
    home_str = uinfo.get("home") or ""
    if not home_str:
        if OS_KEY == "linux":
            home_str = f"/home/{username}"
        elif OS_KEY == "macos":
            home_str = f"/Users/{username}"
        else:
            return None
    p = Path(home_str)
    return p if p.is_dir() else None


def get_user_ssh_key(username: str, users: list[dict]) -> dict:
    home = _resolve_user_home(username, users)
    if not home:
        return {"exists": False, "profile_missing": True, "public_key": "", "path": ""}
    pub = home / ".ssh" / "id_ed25519.pub"
    if pub.is_file():
        try:
            return {"exists": True, "profile_missing": False, "public_key": pub.read_text(encoding="utf-8", errors="replace").strip(), "path": str(pub)}
        except OSError:
            pass
    # Fallback check for id_rsa.pub
    rsa_pub = home / ".ssh" / "id_rsa.pub"
    if rsa_pub.is_file():
        try:
            return {"exists": True, "profile_missing": False, "public_key": rsa_pub.read_text(encoding="utf-8", errors="replace").strip(), "path": str(rsa_pub)}
        except OSError:
            pass
    return {"exists": False, "profile_missing": False, "public_key": "", "path": str(pub)}


def generate_user_ssh_key(username: str, email: str, users: list[dict]) -> tuple[bool, dict]:
    home = _resolve_user_home(username, users)
    if not home:
        return False, {"error": f"Home folder for '{username}' does not exist yet (user must log in once on Windows first)."}
    ssh_dir = home / ".ssh"
    key_file = ssh_dir / "id_ed25519"
    pub_file = ssh_dir / "id_ed25519.pub"
    if pub_file.is_file():
        return True, get_user_ssh_key(username, users)
    comment = (email or "").strip() or f"{username}@{platform.node() or 'crossos'}"
    try:
        if OS_KEY in ("linux", "macos"):
            cmd = f"""
set -e
sudo -H -u "{username}" mkdir -p "{ssh_dir}"
sudo -H -u "{username}" chmod 700 "{ssh_dir}"
sudo -H -u "{username}" ssh-keygen -t ed25519 -N "" -C "$CROSSOS_SSH_COMMENT" -f "{key_file}"
"""
            env = os.environ.copy()
            env["CROSSOS_SSH_COMMENT"] = comment
            rc, out, err = run_quick(["bash", "-c", cmd], timeout=20, env=env)
            if rc != 0:
                return False, {"error": err or out or "ssh-keygen failed"}
        else:
            ssh_dir.mkdir(parents=True, exist_ok=True)
            rc, out, err = run_quick(["ssh-keygen", "-t", "ed25519", "-N", "", "-C", comment, "-f", str(key_file)], timeout=20)
            if rc != 0:
                return False, {"error": err or out or "ssh-keygen failed"}
            run_quick(["icacls", str(key_file), "/inheritance:r", "/grant:r", f"{username}:(F)"], timeout=10)
        return True, get_user_ssh_key(username, users)
    except Exception as exc:
        return False, {"error": str(exc)}


IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def get_wallpaper_quick_roots() -> list[dict]:
    roots: list[tuple[str, Path]] = []
    if OS_KEY == "windows":
        roots.append(("C:\\shared", Path(r"C:\shared")))
        roots.append(("Pictures", Path(os.environ.get("USERPROFILE", "")) / "Pictures"))
        roots.append(("Windows Wallpapers", Path(r"C:\Windows\Web\Wallpaper")))
        roots.append(("Account Pictures", Path(r"C:\ProgramData\Microsoft\User Account Pictures")))
        roots.append(("Repo", REPO_ROOT))
    elif OS_KEY == "macos":
        roots.append(("Shared", Path("/Users/Shared")))
        admin_u = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
        if admin_u and admin_u != "root":
            roots.append(("Pictures", Path(f"/Users/{admin_u}/Pictures")))
        roots.append(("User Pictures", Path("/Library/User Pictures")))
        roots.append(("macOS Wallpapers", Path("/System/Library/Desktop Pictures")))
        roots.append(("Repo", REPO_ROOT))
    else:
        roots.append(("/shared", Path("/shared")))
        admin_u = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
        if admin_u and admin_u != "root":
            roots.append(("Pictures", Path(f"/home/{admin_u}/Pictures")))
        roots.append(("System Wallpapers", Path("/usr/share/backgrounds")))
        roots.append(("Icons / Pixmaps", Path("/usr/share/pixmaps")))
        roots.append(("Repo", REPO_ROOT))
    return [{"label": lbl, "path": str(p)} for lbl, p in roots if p.exists() and p.is_dir()]


def browse_wallpaper_dir(dir_str: str) -> dict:
    roots = get_wallpaper_quick_roots()
    if not dir_str:
        target = Path(roots[0]["path"]) if roots else REPO_ROOT
    else:
        target = Path(dir_str).expanduser()
    if not target.exists() or not target.is_dir():
        target = Path(roots[0]["path"]) if roots else REPO_ROOT
    dirs = []
    images = []
    try:
        for entry in sorted(target.iterdir(), key=lambda x: x.name.lower()):
            if entry.name.startswith("."):
                continue
            try:
                if entry.is_dir():
                    dirs.append({"name": entry.name, "path": str(entry)})
                elif entry.is_file() and entry.suffix.lower() in IMAGE_EXTS:
                    images.append({"name": entry.name, "path": str(entry), "size_human": format_bytes(entry.stat().st_size)})
            except OSError:
                pass
    except OSError:
        pass
    parent = str(target.parent) if target.parent != target else ""
    return {"cwd": str(target), "parent": parent, "roots": roots, "dirs": dirs[:120], "images": images[:120]}


def needs_gui_admin_unlock_now() -> bool:
    """Return True if admin privileges are not yet unlocked/elevated for the current OS."""
    if OS_KEY == "macos":
        return os.geteuid() != 0 and not MAC_SUDO.is_cached()
    if OS_KEY == "linux":
        return os.geteuid() != 0
    return not is_admin()


def step_needs_admin(step: dict) -> bool:
    """Return True if executing this plan step requires admin/sudo privileges."""
    if OS_KEY in ("linux", "windows"):
        return True
    spec = step.get("_exec") or {}
    stype = spec.get("type") or ""
    if stype == "brew_formula":
        return False
    if stype in ("pin_apps_dock", "apply_terminal_default_dir"):
        curr = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
        users = spec.get("users") or []
        return any(u.get("username") and u.get("username") != curr for u in users)
    return True


def build_upgrade_all_plan() -> list[dict]:
    """Build a 1-click plan to upgrade all currently installed apps on the current OS."""
    if OS_KEY == "windows":
        wg = get_winget_exe()
        return [{
            "id": "upgrade_all_win",
            "title": "Upgrade All Installed Windows Packages (winget upgrade --all)",
            "category": "maintenance",
            "target": "System",
            "mode": "Immediate",
            "command_preview": f'"{wg}" upgrade --all --silent --accept-package-agreements --accept-source-agreements --disable-interactivity',
            "_exec": {"type": "cmd", "command": f'"{wg}" upgrade --all --silent --accept-package-agreements --accept-source-agreements --disable-interactivity'},
        }]
    if OS_KEY == "linux":
        return [{
            "id": "upgrade_all_lin",
            "title": "Upgrade All Installed APT Packages (Snap-Free)",
            "category": "maintenance",
            "target": "System",
            "mode": "Immediate",
            "command_preview": "apt-get update && apt-get upgrade -y && apt-get autoremove -y",
            "_exec": {"type": "bash", "command": "export DEBIAN_FRONTEND=noninteractive; apt-get update && apt-get upgrade -y && apt-get autoremove -y"},
        }]
    brew = get_brew_exe()
    mac_steps = [
        {
            "id": "upgrade_all_mac_update",
            "title": "Update Homebrew Index",
            "category": "maintenance",
            "target": "System",
            "mode": "Immediate",
            "needs_admin": False,
            "command_preview": f"{brew} update",
            "_exec": {"type": "bash", "command": f'"{brew}" update'},
        },
        {
            "id": "upgrade_all_mac_upgrade",
            "title": "Upgrade All Homebrew Formulae & Casks",
            "category": "maintenance",
            "target": "System",
            "mode": "Immediate",
            "needs_admin": True,
            "command_preview": f"{brew} upgrade",
            "_exec": {"type": "bash", "command": f'"{brew}" upgrade'},
        },
    ]
    return mac_steps


# ---------------------------------------------------------------------------
# Sleep Inhibition & Sudo Keepalive Helpers
# ---------------------------------------------------------------------------

class SleepInhibitor:
    def __init__(self) -> None:
        self._proc = None

    def start(self) -> None:
        try:
            if OS_KEY == "windows":
                ES_CONTINUOUS = 0x80000000
                ES_SYSTEM_REQUIRED = 0x00000001
                ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
            elif OS_KEY == "macos" and shutil.which("caffeinate"):
                self._proc = subprocess.Popen(
                    ["caffeinate", "-dimsu", "-w", str(os.getpid())],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            elif OS_KEY == "linux" and shutil.which("systemd-inhibit"):
                self._proc = subprocess.Popen(
                    ["systemd-inhibit", "--what=idle:sleep", "--who=CrossOS Setup", "--why=Running OS Setup", "sleep", "28800"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
        except Exception:
            pass

    def stop(self) -> None:
        try:
            if OS_KEY == "windows":
                ES_CONTINUOUS = 0x80000000
                ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
            elif self._proc is not None:
                self._proc.terminate()
                self._proc = None
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Execution Plan Builder & Background Runner
# ---------------------------------------------------------------------------

def build_execution_plan(payload: dict, catalog_items: list[dict], users: list[dict]) -> list[dict]:
    """Turn UI selections into a deterministic ordered list of executable steps."""
    selected_ids = set(payload.get("selected_ids") or [])
    snap_opts = payload.get("snap_cleanup") or {}
    system_tweaks = payload.get("system_tweaks") or {}
    apply_system_tweaks = bool(payload.get("apply_system_tweaks", False))
    user_configs = payload.get("user_configs") or {}

    steps: list[dict] = []

    # 1. Linux Snap Cleanup (runs BEFORE other installs so Ubuntu starts clean & snap-free!)
    if OS_KEY == "linux" and snap_opts.get("enabled"):
        if snap_opts.get("install_deb_firefox_first", True):
            ff_script = str(REPO_ROOT / "lin" / "installers" / "install_app_firefox.sh")
            steps.append({
                "id": "snap_pre_firefox",
                "title": "Install Native .deb Firefox Before Removing Snap",
                "category": "snap_cleanup",
                "target": "System",
                "mode": "Immediate",
                "command_preview": ff_script,
                "remove_meta": {"kind": "snap_pre_firefox"},
                "_exec": {"type": "script", "path": ff_script},
            })
            # Avoid running Firefox twice if also checked in day_to_day
            selected_ids.discard("lin_firefox")

        if snap_opts.get("backup_user_data", True):
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            bdir = f"/shared/snap_backup_{ts}"
            steps.append({
                "id": "snap_backup",
                "title": f"Back Up Existing ~/snap User Data to {bdir}",
                "category": "snap_cleanup",
                "target": "System",
                "mode": "Immediate",
                "command_preview": f"mkdir -p {bdir} && copy /home/*/snap -> {bdir}",
                "remove_meta": {"kind": "snap_backup"},
                "_exec": {"type": "lin_snap_backup", "backup_dir": bdir},
            })

        steps.append({
            "id": "snap_purge_all",
            "title": "Remove All Snap Apps, Purge snapd & Block Future Snaps",
            "category": "snap_cleanup",
            "target": "System",
            "mode": "Immediate",
            "command_preview": "snap remove (all) + apt purge -y snapd + rm -rf /snap /var/snap ~/snap + pin /etc/apt/preferences.d/nosnap.pref",
            "remove_meta": {"kind": "snap_cleanup"},
            "_exec": {"type": "lin_snap_purge", "delete_user_data": bool(snap_opts.get("delete_user_data", True))},
        })

    # 2. System-Wide OS Tweaks (applied globally, then overridden per-user below where configured)
    if apply_system_tweaks and isinstance(system_tweaks, dict) and system_tweaks:
        summary_pairs = ", ".join(f"{k}={'ON' if v else 'OFF'}" for k, v in system_tweaks.items())
        steps.append({
            "id": "apply_system_tweaks",
            "title": "Apply System-Wide OS Tweaks (All Users Default)",
            "category": "system_settings",
            "target": "System (All Users)",
            "mode": "Immediate",
            "command_preview": f"System-wide OS tweaks: {summary_pairs}",
            "remove_meta": {"kind": "system_tweaks"},
            "_exec": {"type": "apply_system_tweaks", "tweaks": dict(system_tweaks)},
        })

    # Build payload fields for Dock / Taskbar configuration & default terminal directory
    dock_cfg = payload.get("dock_config") or {}
    raw_pinned = list(payload.get("pinned_ids") or []) + list(dock_cfg.get("add_catalog_ids") or [])
    pinned_ids: list[str] = []
    for pid in raw_pinned:
        if pid in APP_PIN_TARGETS and pid not in pinned_ids:
            pinned_ids.append(pid)
    dock_remove_items = [str(x).strip() for x in (dock_cfg.get("remove_items") or []) if str(x).strip()]
    dock_add_paths = [str(x).strip() for x in (dock_cfg.get("add_paths") or []) if str(x).strip()]
    dock_replace_defaults = bool(dock_cfg.get("replace_defaults", False))
    dock_explicit_enabled = dock_cfg.get("enabled")
    include_terminal_pin = bool(dock_cfg.get("add_terminal", False)) or bool(apply_system_tweaks and system_tweaks.get("pin_terminal_dock"))
    terminal_default_dir = (payload.get("terminal_default_dir") or "").strip()
    shared_writable_dir = (payload.get("shared_writable_dir") or "").strip()

    # 3. System Settings -> Base Dev -> IDE -> Day-to-Day (ordered cleanly)
    category_order = ["system_settings", "base_dev", "ide", "day_to_day"]
    for cat in category_order:
        for item in catalog_items:
            if item["category"] == cat and item["id"] in selected_ids:
                steps.append({
                    "id": item["id"],
                    "title": item["name"],
                    "category": cat,
                    "target": "System",
                    "mode": "Immediate",
                    "command_preview": item["command_preview"],
                    "reboot_hint": item.get("reboot_hint", False),
                    "remove_meta": {"kind": "catalog", "id": item["id"]},
                    "_exec": item["_exec"],
                })

    # 3b. Configure Dock / Taskbar (Remove unwanted items & Pin Terminal / installed / catalog apps) AFTER installs finish
    dock_has_ops = bool(dock_remove_items or pinned_ids or dock_add_paths or include_terminal_pin or dock_replace_defaults)
    dock_should_run = dock_has_ops and (dock_explicit_enabled is not False)
    if dock_should_run:
        cat_names = {i["id"]: i["name"] for i in catalog_items}
        add_labels = (
            (["Terminal"] if include_terminal_pin else [])
            + [cat_names.get(pid, pid) for pid in pinned_ids]
            + [Path(p).stem for p in dock_add_paths]
        )
        rem_labels = [Path(r).stem if r.lower().endswith(".app") else r.replace(".desktop", "") for r in dock_remove_items]
        dock_label = "Dock" if OS_KEY == "macos" else "Taskbar"
        title_parts = []
        cmd_parts = []
        if rem_labels:
            title_parts.append(f"remove {len(rem_labels)}")
            cmd_parts.append(f"Remove from {dock_label}: {', '.join(rem_labels)}")
        elif dock_replace_defaults:
            title_parts.append("replace defaults")
            cmd_parts.append(f"Replace default {dock_label} pins")
        if add_labels:
            title_parts.append(f"pin {len(add_labels)}: {', '.join(add_labels[:3])}{'…' if len(add_labels) > 3 else ''}")
            cmd_parts.append(f"Pin to {dock_label}: {', '.join(add_labels)}")
        steps.append({
            "id": "pin_apps_dock",
            "title": f"Configure {dock_label} ({'; '.join(title_parts)})",
            "category": "system_settings",
            "target": "System (All Users)",
            "mode": "Immediate",
            "command_preview": " | ".join(cmd_parts),
            "remove_meta": {"kind": "dock_config"},
            "_exec": {
                "type": "pin_apps_dock",
                "pinned_ids": pinned_ids,
                "include_terminal": include_terminal_pin,
                "remove_items": dock_remove_items,
                "add_paths": dock_add_paths,
                "replace_defaults": dock_replace_defaults,
                "users": [{"username": u["username"], "home": u.get("home", "")} for u in users],
            },
        })

    # 3c. Default Starting Folder for Terminal / CMD (Dev Tweak)
    if terminal_default_dir:
        steps.append({
            "id": "apply_terminal_default_dir",
            "title": f"Set Default Terminal / CMD Folder ({terminal_default_dir})",
            "category": "base_dev",
            "target": "System (All Users)",
            "mode": "Immediate",
            "command_preview": f"Configure interactive terminal/CMD default starting directory -> {terminal_default_dir}",
            "remove_meta": {"kind": "terminal_default_dir"},
            "_exec": {
                "type": "apply_terminal_default_dir",
                "directory": terminal_default_dir,
                "users": [{"username": u["username"], "home": u.get("home", "")} for u in users],
            },
        })

    # 3c2. Shared Writable Folder & Permission Sanitizer (All Users + Inheritable ACLs + Git repos)
    if shared_writable_dir:
        ok_sd, norm_sd = validate_shared_writable_dir(shared_writable_dir)
        disp_sd = norm_sd if ok_sd else shared_writable_dir
        steps.append({
            "id": "apply_shared_writable_dir",
            "title": f"Configure & Sanitize Shared Writable Folder ({disp_sd})",
            "category": "system_settings",
            "target": "System (All Users)",
            "mode": "Immediate",
            "command_preview": f"Apply inheritable all-user write permissions & sanitize existing files/Git repos -> {disp_sd}",
            "remove_meta": {"kind": "shared_writable_dir"},
            "_exec": {
                "type": "apply_shared_writable_dir",
                "directory": disp_sd,
            },
        })

    # 3d. Set Firefox as Default Browser (runs AFTER Firefox installation if selected)
    if apply_system_tweaks and system_tweaks.get("default_browser_firefox"):
        steps.append({
            "id": "set_default_browser_firefox",
            "title": "Set Firefox as Default Web Browser",
            "category": "system_settings",
            "target": "System",
            "mode": "Immediate",
            "command_preview": "Register Firefox as default browser (OS-specific handler)",
            "remove_meta": {"kind": "default_browser_firefox"},
            "_exec": {
                "type": "set_default_browser_firefox",
                "users": [{"username": u["username"], "home": u.get("home", "")} for u in users],
            },
        })

    # 4. Per-User Scripts, Git Identity, Wallpaper & Per-User Tweak Overrides
    user_map = {u["username"]: u for u in users}
    for uname, cfg in user_configs.items():
        if uname not in user_map:
            continue
        uinfo = user_map[uname]
        tasks = list(cfg.get("tasks") or [])
        privacy_options = [p for p in (cfg.get("privacy_options") or []) if isinstance(p, str) and p.strip()]
        avatar_path = resolve_profile_asset(cfg.get("avatar_path") or "")
        wallpaper_path = resolve_profile_asset(cfg.get("wallpaper_path") or "")
        git_name = (cfg.get("git_name") or "").strip()
        git_email = (cfg.get("git_email") or "").strip()
        raw_overrides = cfg.get("tweak_overrides") or {}
        active_overrides = {k: v for k, v in raw_overrides.items() if v in ("enable", "disable")}

        if not tasks and not privacy_options and not avatar_path and not wallpaper_path and not active_overrides and not git_name and not git_email:
            continue

        if OS_KEY == "windows":
            mode = "Immediate" if uinfo.get("is_current") else "First Login"
            base_exec = {
                "type": "win_user_tasks",
                "username": uname,
                "is_current": bool(uinfo.get("is_current")),
                "profile_exists": bool(uinfo.get("profile_exists")),
                "home": uinfo.get("home") or "",
                "sid": uinfo.get("sid") or "",
            }
            for tid in tasks:
                steps.append({
                    "id": f"user_win_{uname}_{tid}",
                    "title": f"User '{uname}': {tid}",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": mode,
                    "command_preview": (
                        f"Run Windows user task '{tid}' now for '{uname}'"
                        if mode == "Immediate"
                        else f"Stage Windows user task '{tid}' for '{uname}' on first login"
                    ),
                    "remove_meta": {"kind": "user_task", "username": uname, "task": tid},
                    "_exec": {**base_exec, "step_tag": f"task_{tid}", "tasks": [tid]},
                })
            if privacy_options:
                steps.append({
                    "id": f"user_win_{uname}_privacy",
                    "title": f"User '{uname}': Privacy & First-Login Hardening ({len(privacy_options)} option(s))",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": mode,
                    "command_preview": f"Apply Windows privacy & OOBE policies for {uname}: {', '.join(privacy_options)}",
                    "remove_meta": {"kind": "user_privacy", "username": uname},
                    "_exec": {**base_exec, "step_tag": "privacy", "privacy_options": privacy_options},
                })
            if git_name or git_email:
                steps.append({
                    "id": f"user_win_{uname}_git",
                    "title": f"User '{uname}': Configure Git Identity ({git_name or git_email})",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": mode,
                    "command_preview": f"git config --global user.name / user.email for {uname}",
                    "remove_meta": {"kind": "user_git", "username": uname},
                    "_exec": {**base_exec, "step_tag": "git", "git_name": git_name, "git_email": git_email},
                })
            if avatar_path:
                steps.append({
                    "id": f"user_win_{uname}_avatar",
                    "title": f"User '{uname}': Set User Picture ({Path(avatar_path).name})",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": "Immediate",
                    "command_preview": f"Set Windows AccountPictures for {uname} -> {avatar_path}",
                    "remove_meta": {"kind": "user_avatar", "username": uname},
                    "_exec": {**base_exec, "step_tag": "avatar", "avatar_path": avatar_path},
                })
            if wallpaper_path:
                steps.append({
                    "id": f"user_win_{uname}_wallpaper",
                    "title": f"User '{uname}': Set Wallpaper ({Path(wallpaper_path).name})",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": mode,
                    "command_preview": f"Stage/apply Windows wallpaper for {uname} -> {wallpaper_path}",
                    "remove_meta": {"kind": "user_wallpaper", "username": uname},
                    "_exec": {**base_exec, "step_tag": "wallpaper", "wallpaper_path": wallpaper_path},
                })
            if active_overrides:
                ov_str = ", ".join(f"{k}={v}" for k, v in active_overrides.items())
                steps.append({
                    "id": f"user_win_{uname}_overrides",
                    "title": f"User '{uname}': OS Tweak Overrides ({ov_str})",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": mode,
                    "command_preview": f"Apply Windows per-user tweak overrides for {uname}: {ov_str}",
                    "remove_meta": {"kind": "user_overrides", "username": uname},
                    "_exec": {**base_exec, "step_tag": "overrides", "tweak_overrides": active_overrides},
                })
        elif OS_KEY == "linux":
            home = uinfo.get("home") or f"/home/{uname}"
            for tid in tasks:
                steps.append({
                    "id": f"user_lin_{uname}_{tid}",
                    "title": f"User '{uname}': {tid}",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": "Immediate",
                    "command_preview": f"sudo -H -u {uname} ({tid})",
                    "remove_meta": {"kind": "user_task", "username": uname, "task": tid},
                    "_exec": {"type": "lin_user_task", "username": uname, "home": home, "task": tid},
                })
            if privacy_options:
                steps.append({
                    "id": f"user_lin_{uname}_privacy",
                    "title": f"User '{uname}': Privacy & First-Login Hardening ({len(privacy_options)} option(s))",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": "Immediate",
                    "command_preview": f"Apply Linux privacy options for {uname}: {', '.join(privacy_options)}",
                    "remove_meta": {"kind": "user_privacy", "username": uname},
                    "_exec": {"type": "lin_user_privacy", "username": uname, "home": home, "privacy_options": privacy_options},
                })
            if git_name or git_email:
                steps.append({
                    "id": f"user_lin_{uname}_git",
                    "title": f"User '{uname}': Configure Git Identity ({git_name or git_email})",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": "Immediate",
                    "command_preview": f"sudo -H -u {uname} git config --global user.name / user.email",
                    "remove_meta": {"kind": "user_git", "username": uname},
                    "_exec": {"type": "unix_user_git_identity", "username": uname, "git_name": git_name, "git_email": git_email},
                })
            if avatar_path:
                steps.append({
                    "id": f"user_lin_{uname}_avatar",
                    "title": f"User '{uname}': Set User Picture ({Path(avatar_path).name})",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": "Immediate",
                    "command_preview": f"Set AccountsService icon & ~/.face for {uname} -> {avatar_path}",
                    "remove_meta": {"kind": "user_avatar", "username": uname},
                    "_exec": {"type": "lin_user_avatar", "username": uname, "home": home, "avatar_path": avatar_path},
                })
            if wallpaper_path:
                steps.append({
                    "id": f"user_lin_{uname}_wallpaper",
                    "title": f"User '{uname}': Set Wallpaper ({Path(wallpaper_path).name})",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": "Immediate",
                    "command_preview": f"Set KDE/GNOME wallpaper for {uname} -> {wallpaper_path}",
                    "remove_meta": {"kind": "user_wallpaper", "username": uname},
                    "_exec": {"type": "lin_user_wallpaper", "username": uname, "home": home, "wallpaper_path": wallpaper_path},
                })
            if active_overrides:
                ov_str = ", ".join(f"{k}={v}" for k, v in active_overrides.items())
                steps.append({
                    "id": f"user_lin_{uname}_overrides",
                    "title": f"User '{uname}': OS Tweak Overrides ({ov_str})",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": "Immediate",
                    "command_preview": f"Apply per-user overrides for {uname}: {ov_str}",
                    "remove_meta": {"kind": "user_overrides", "username": uname},
                    "_exec": {"type": "lin_user_overrides", "username": uname, "home": home, "overrides": active_overrides},
                })
        elif OS_KEY == "macos":
            home = uinfo.get("home") or f"/Users/{uname}"
            for tid in tasks:
                steps.append({
                    "id": f"user_mac_{uname}_{tid}",
                    "title": f"User '{uname}': {tid}",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": "Immediate",
                    "command_preview": f"sudo -H -u {uname} ({tid})",
                    "remove_meta": {"kind": "user_task", "username": uname, "task": tid},
                    "_exec": {"type": "mac_user_task", "username": uname, "home": home, "task": tid},
                })
            if privacy_options:
                steps.append({
                    "id": f"user_mac_{uname}_privacy",
                    "title": f"User '{uname}': Privacy & Setup Hardening ({len(privacy_options)} option(s))",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": "Immediate",
                    "command_preview": f"Apply macOS privacy options for {uname}: {', '.join(privacy_options)}",
                    "remove_meta": {"kind": "user_privacy", "username": uname},
                    "_exec": {"type": "mac_user_privacy", "username": uname, "home": home, "privacy_options": privacy_options},
                })
            if git_name or git_email:
                steps.append({
                    "id": f"user_mac_{uname}_git",
                    "title": f"User '{uname}': Configure Git Identity ({git_name or git_email})",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": "Immediate",
                    "command_preview": f"sudo -H -u {uname} git config --global user.name / user.email",
                    "remove_meta": {"kind": "user_git", "username": uname},
                    "_exec": {"type": "unix_user_git_identity", "username": uname, "git_name": git_name, "git_email": git_email},
                })
            if avatar_path:
                steps.append({
                    "id": f"user_mac_{uname}_avatar",
                    "title": f"User '{uname}': Set User Picture ({Path(avatar_path).name})",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": "Immediate",
                    "command_preview": f"Import JPEGPhoto + Picture into macOS Open Directory for {uname}",
                    "remove_meta": {"kind": "user_avatar", "username": uname},
                    "_exec": {"type": "mac_user_avatar", "username": uname, "home": home, "avatar_path": avatar_path},
                })
            if wallpaper_path:
                steps.append({
                    "id": f"user_mac_{uname}_wallpaper",
                    "title": f"User '{uname}': Set Wallpaper ({Path(wallpaper_path).name})",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": "Immediate",
                    "command_preview": f"Copy wallpaper to {home}/Pictures and set macOS desktop picture for {uname}",
                    "remove_meta": {"kind": "user_wallpaper", "username": uname},
                    "_exec": {"type": "mac_user_wallpaper", "username": uname, "home": home, "wallpaper_path": wallpaper_path},
                })
            if active_overrides:
                ov_str = ", ".join(f"{k}={v}" for k, v in active_overrides.items())
                steps.append({
                    "id": f"user_mac_{uname}_overrides",
                    "title": f"User '{uname}': OS Tweak Overrides ({ov_str})",
                    "category": "users",
                    "target": f"User: {uname}",
                    "mode": "Immediate",
                    "command_preview": f"Apply per-user defaults overrides for {uname}: {ov_str}",
                    "remove_meta": {"kind": "user_overrides", "username": uname},
                    "_exec": {"type": "mac_user_overrides", "username": uname, "home": home, "overrides": active_overrides},
                })

    cart_step_ids = payload.get("cart_step_ids")
    if isinstance(cart_step_ids, list):
        allowed = set(str(x) for x in cart_step_ids)
        steps = [s for s in steps if s["id"] in allowed]

    for s in steps:
        s["needs_admin"] = step_needs_admin(s)
    return steps


# ---------------------------------------------------------------------------
# Persistent Local Profile Folder (<repo>/profile/), Asset Store, ZIP & Live Diff Engine
# ---------------------------------------------------------------------------

_PROFILE_LOCK = threading.Lock()


def ensure_profile_dir() -> Path:
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    (PROFILE_ASSETS_DIR / "wallpapers").mkdir(parents=True, exist_ok=True)
    (PROFILE_ASSETS_DIR / "avatars").mkdir(parents=True, exist_ok=True)
    if OS_KEY != "windows":
        try:
            os.chmod(PROFILE_DIR, 0o755)
            os.chmod(PROFILE_ASSETS_DIR, 0o755)
        except OSError:
            pass
    return PROFILE_DIR


def _chown_profile_path(p: Path) -> None:
    """Keep profile files owned by the real desktop user when running under sudo on Linux."""
    if OS_KEY == "windows" or os.geteuid() != 0:
        return
    sudo_u = os.environ.get("SUDO_USER")
    if not sudo_u or sudo_u == "root":
        return
    try:
        import pwd
        pw = pwd.getpwnam(sudo_u)
        os.chown(p, pw.pw_uid, pw.pw_gid)
    except Exception:
        pass


def file_sha8(path_str: str) -> str:
    try:
        h = hashlib.sha256()
        with open(path_str, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()[:8]
    except OSError:
        return ""


def resolve_profile_asset(path_str: str) -> str:
    """Resolve a profile-relative asset path (assets/...) into an absolute path safely."""
    raw = (path_str or "").strip()
    if not raw:
        return ""
    norm = raw.replace("\\", "/")
    if norm.startswith("assets/"):
        candidate = (PROFILE_DIR / norm).resolve()
        try:
            candidate.relative_to(PROFILE_DIR.resolve())
            return str(candidate)
        except ValueError:
            return ""
    return raw


def _canonical_app_key(app_id: str) -> str:
    s = str(app_id or "").strip()
    return re.sub(r"^(win|lin|mac)_", "", s)


def _os_catalog_prefix() -> str:
    return "win_" if OS_KEY == "windows" else ("mac_" if OS_KEY == "macos" else "lin_")


def _map_canonical_to_os_ids(canonical_list: list[str], valid_ids: set[str]) -> list[str]:
    pref = _os_catalog_prefix()
    out: list[str] = []
    for raw in canonical_list or []:
        s = str(raw or "").strip()
        if not s:
            continue
        if s in valid_ids:
            cand = s
        else:
            cand = pref + _canonical_app_key(s)
            if cand not in valid_ids:
                continue
        if cand not in out:
            out.append(cand)
    return out


def default_profile() -> dict:
    return {
        "crossos_profile_version": 4,
        "name": "Default Profile",
        "updated_at": "",
        "selected_apps": [],
        "pinned_apps": [],
        "terminal_default_dir": "",
        "shared_writable_dir_by_os": {},
        "apply_system_tweaks": False,
        "system_tweaks": {},
        "dock_config": {
            "enabled": False,
            "add_terminal": True,
            "replace_defaults": False,
            "remove_items_by_os": {},
            "add_paths_by_os": {},
        },
        "snap_cleanup": {
            "enabled": False,
            "install_deb_firefox_first": True,
            "backup_user_data": True,
            "delete_user_data": True,
        },
        "users": {},
        "post_action": "none",
        "power_only_on_success": False,
    }


def _normalize_profile_dict(raw: dict, existing: dict | None = None) -> dict:
    """Normalize v2/v3/v4 profile JSON into canonical v4 schema while preserving other-OS settings."""
    base = default_profile()
    if isinstance(existing, dict):
        if isinstance(existing.get("name"), str) and existing["name"].strip():
            base["name"] = existing["name"].strip()[:64]
        # Preserve other-OS dock lists and tweaks from existing profile on disk
        ex_dock = existing.get("dock_config") or {}
        if isinstance(ex_dock.get("remove_items_by_os"), dict):
            base["dock_config"]["remove_items_by_os"] = {
                str(k): [str(x) for x in v] for k, v in ex_dock["remove_items_by_os"].items() if isinstance(v, list)
            }
        if isinstance(ex_dock.get("add_paths_by_os"), dict):
            base["dock_config"]["add_paths_by_os"] = {
                str(k): [str(x) for x in v] for k, v in ex_dock["add_paths_by_os"].items() if isinstance(v, list)
            }
        if isinstance(existing.get("system_tweaks"), dict):
            base["system_tweaks"] = {str(k): bool(v) for k, v in existing["system_tweaks"].items()}
        if isinstance(existing.get("shared_writable_dir_by_os"), dict):
            base["shared_writable_dir_by_os"] = {
                str(k): str(v).strip() for k, v in existing["shared_writable_dir_by_os"].items() if isinstance(v, str)
            }

    if not isinstance(raw, dict):
        return base

    if isinstance(raw.get("name"), str) and raw["name"].strip():
        base["name"] = raw["name"].strip()[:64]

    # Selected apps (support both v4 selected_apps and v2/v3 selected_ids)
    raw_sel = raw.get("selected_apps") if isinstance(raw.get("selected_apps"), list) else raw.get("selected_ids")
    if isinstance(raw_sel, list):
        seen_s: list[str] = []
        for x in raw_sel:
            ck = _canonical_app_key(x)
            if ck and ck not in seen_s:
                seen_s.append(ck)
        base["selected_apps"] = seen_s

    # Pinned apps (support v4 pinned_apps, v2/v3 pinned_ids, dock_config.add_catalog_ids)
    raw_dc = raw.get("dock_config") if isinstance(raw.get("dock_config"), dict) else {}
    raw_pin = []
    if isinstance(raw.get("pinned_apps"), list):
        raw_pin.extend(raw["pinned_apps"])
    if isinstance(raw.get("pinned_ids"), list):
        raw_pin.extend(raw["pinned_ids"])
    if isinstance(raw_dc.get("add_catalog_ids"), list):
        raw_pin.extend(raw_dc["add_catalog_ids"])
    seen_p: list[str] = []
    for x in raw_pin:
        ck = _canonical_app_key(x)
        if ck and ck not in seen_p:
            seen_p.append(ck)
    base["pinned_apps"] = seen_p

    if isinstance(raw.get("terminal_default_dir"), str):
        base["terminal_default_dir"] = raw["terminal_default_dir"].strip()

    if isinstance(raw.get("shared_writable_dir_by_os"), dict):
        for ok, ov in raw["shared_writable_dir_by_os"].items():
            if isinstance(ov, str):
                base["shared_writable_dir_by_os"][str(ok)] = ov.strip()
    if isinstance(raw.get("shared_writable_dir"), str):
        os_slot = str(raw.get("os") or OS_KEY)
        base["shared_writable_dir_by_os"][os_slot] = raw["shared_writable_dir"].strip()

    if isinstance(raw.get("apply_system_tweaks"), bool):
        base["apply_system_tweaks"] = raw["apply_system_tweaks"]

    if isinstance(raw.get("system_tweaks"), dict):
        for k, v in raw["system_tweaks"].items():
            if k == "pin_terminal_dock":
                continue
            base["system_tweaks"][str(k)] = bool(v)

    legacy_term = bool((raw.get("system_tweaks") or {}).get("pin_terminal_dock"))
    if raw_dc:
        base["dock_config"]["enabled"] = bool(raw_dc.get("enabled", False))
        base["dock_config"]["add_terminal"] = bool(raw_dc.get("add_terminal", legacy_term))
        base["dock_config"]["replace_defaults"] = bool(raw_dc.get("replace_defaults", False))
        if isinstance(raw_dc.get("remove_items_by_os"), dict):
            for ok, ov in raw_dc["remove_items_by_os"].items():
                if isinstance(ov, list):
                    base["dock_config"]["remove_items_by_os"][str(ok)] = [str(x) for x in ov if str(x).strip()]
        if isinstance(raw_dc.get("remove_items"), list):
            os_slot = str(raw.get("os") or OS_KEY)
            base["dock_config"]["remove_items_by_os"][os_slot] = [str(x) for x in raw_dc["remove_items"] if str(x).strip()]
        if isinstance(raw_dc.get("add_paths_by_os"), dict):
            for ok, ov in raw_dc["add_paths_by_os"].items():
                if isinstance(ov, list):
                    base["dock_config"]["add_paths_by_os"][str(ok)] = [str(x) for x in ov if str(x).strip()]
        if isinstance(raw_dc.get("add_paths"), list):
            os_slot = str(raw.get("os") or OS_KEY)
            base["dock_config"]["add_paths_by_os"][os_slot] = [str(x) for x in raw_dc["add_paths"] if str(x).strip()]
    elif legacy_term or seen_p:
        base["dock_config"]["enabled"] = True
        base["dock_config"]["add_terminal"] = legacy_term

    if isinstance(raw.get("snap_cleanup"), dict):
        for k in ("enabled", "install_deb_firefox_first", "backup_user_data", "delete_user_data"):
            if k in raw["snap_cleanup"]:
                base["snap_cleanup"][k] = bool(raw["snap_cleanup"][k])

    # Users (support v4 users dict, v2/v3 users_blueprint list, and user_configs dict)
    users_out: dict[str, dict] = {}
    if isinstance(raw.get("users"), dict):
        for uname, ucfg in raw["users"].items():
            if isinstance(ucfg, dict) and str(uname).strip():
                u = str(uname).strip()
                users_out[u] = {
                    "username": u,
                    "display_name": str(ucfg.get("display_name") or u),
                    "is_admin": bool(ucfg.get("is_admin", False)),
                    "tasks": [str(x) for x in (ucfg.get("tasks") or []) if str(x).strip()],
                    "privacy_options": [str(x) for x in (ucfg.get("privacy_options") or []) if str(x).strip()],
                    "avatar_path": str(ucfg.get("avatar_path") or ucfg.get("avatar_asset") or "").strip(),
                    "wallpaper_path": str(ucfg.get("wallpaper_path") or ucfg.get("wallpaper_asset") or "").strip(),
                    "git_name": str(ucfg.get("git_name") or "").strip(),
                    "git_email": str(ucfg.get("git_email") or "").strip(),
                    "tweak_overrides": {
                        str(k): str(v) for k, v in (ucfg.get("tweak_overrides") or {}).items()
                        if v in ("enable", "disable")
                    },
                }
    elif isinstance(raw.get("users_blueprint"), list) and raw["users_blueprint"]:
        for bp in raw["users_blueprint"]:
            if not isinstance(bp, dict) or not str(bp.get("username") or "").strip():
                continue
            u = str(bp["username"]).strip()
            users_out[u] = {
                "username": u,
                "display_name": str(bp.get("display_name") or u),
                "is_admin": bool(bp.get("is_admin", False)),
                "tasks": [str(x) for x in (bp.get("tasks") or []) if str(x).strip()],
                "privacy_options": [str(x) for x in (bp.get("privacy_options") or []) if str(x).strip()],
                "avatar_path": str(bp.get("avatar_path") or "").strip(),
                "wallpaper_path": str(bp.get("wallpaper_path") or "").strip(),
                "git_name": str(bp.get("git_name") or "").strip(),
                "git_email": str(bp.get("git_email") or "").strip(),
                "tweak_overrides": {
                    str(k): str(v) for k, v in (bp.get("tweak_overrides") or {}).items()
                    if v in ("enable", "disable")
                },
            }
    elif isinstance(raw.get("user_configs"), dict):
        for uname, ucfg in raw["user_configs"].items():
            if not isinstance(ucfg, dict) or not str(uname).strip():
                continue
            u = str(uname).strip()
            users_out[u] = {
                "username": u,
                "display_name": str(ucfg.get("display_name") or u),
                "is_admin": bool(ucfg.get("is_admin", False)),
                "tasks": [str(x) for x in (ucfg.get("tasks") or []) if str(x).strip()],
                "privacy_options": [str(x) for x in (ucfg.get("privacy_options") or []) if str(x).strip()],
                "avatar_path": str(ucfg.get("avatar_path") or "").strip(),
                "wallpaper_path": str(ucfg.get("wallpaper_path") or "").strip(),
                "git_name": str(ucfg.get("git_name") or "").strip(),
                "git_email": str(ucfg.get("git_email") or "").strip(),
                "tweak_overrides": {
                    str(k): str(v) for k, v in (ucfg.get("tweak_overrides") or {}).items()
                    if v in ("enable", "disable")
                },
            }
    base["users"] = users_out

    if raw.get("post_action") in VALID_POWER_ACTIONS:
        base["post_action"] = raw["post_action"]
    if isinstance(raw.get("power_only_on_success"), bool):
        base["power_only_on_success"] = raw["power_only_on_success"]
    base["updated_at"] = str(raw.get("updated_at") or datetime.now().isoformat(timespec="seconds"))
    return base


def load_profile() -> tuple[dict, bool]:
    with _PROFILE_LOCK:
        if PROFILE_JSON_PATH.is_file():
            try:
                raw = json.loads(PROFILE_JSON_PATH.read_text(encoding="utf-8"))
                return _normalize_profile_dict(raw), True
            except Exception:
                pass
        return default_profile(), False


def save_profile(raw_data: dict, merge_existing: bool = True) -> dict:
    with _PROFILE_LOCK:
        ensure_profile_dir()
        existing = None
        if merge_existing and PROFILE_JSON_PATH.is_file():
            try:
                existing = json.loads(PROFILE_JSON_PATH.read_text(encoding="utf-8"))
            except Exception:
                existing = None
        norm = _normalize_profile_dict(raw_data, existing=existing)
        norm["updated_at"] = datetime.now().isoformat(timespec="seconds")
        tmp = PROFILE_DIR / "profile.json.tmp"
        tmp.write_text(json.dumps(norm, indent=2) + "\n", encoding="utf-8")
        try:
            os.chmod(tmp, 0o644)
        except OSError:
            pass
        _chown_profile_path(tmp)
        os.replace(tmp, PROFILE_JSON_PATH)
        return norm


def import_profile_asset(kind: str, username: str, source_path: str = "", raw_bytes: bytes | None = None, filename: str = "") -> tuple[bool, dict]:
    """Copy or store an image into <repo>/profile/assets/{wallpapers|avatars}/ and return its portable relative path."""
    subdir = "avatars" if kind == "avatar" else "wallpapers"
    safe_user = re.sub(r"[^A-Za-z0-9_-]", "_", (username or "user").strip()) or "user"
    ensure_profile_dir()
    target_dir = PROFILE_ASSETS_DIR / subdir
    target_dir.mkdir(parents=True, exist_ok=True)

    if raw_bytes is not None:
        if len(raw_bytes) > 25 * 1024 * 1024:
            return False, {"error": "Image file exceeds 25 MB limit."}
        ext = Path(filename or "image.jpg").suffix.lower()
        if ext not in IMAGE_EXTS:
            return False, {"error": f"Unsupported image format: {ext or 'unknown'}"}
        data = raw_bytes
    else:
        resolved = resolve_profile_asset(source_path)
        if not resolved or not os.path.isfile(resolved):
            return False, {"error": f"Image file not found: {source_path}"}
        p = Path(resolved)
        ext = p.suffix.lower()
        if ext not in IMAGE_EXTS:
            return False, {"error": f"Unsupported image format: {ext or 'unknown'}"}
        if p.stat().st_size > 25 * 1024 * 1024:
            return False, {"error": "Image file exceeds 25 MB limit."}
        data = p.read_bytes()

    sha8 = hashlib.sha256(data).hexdigest()[:8]
    fname = f"{safe_user}_{sha8}{ext}"
    dest = target_dir / fname

    # Clean old unused copies for this same user+kind
    for old in target_dir.glob(f"{safe_user}_*"):
        if old.name != fname:
            try:
                old.unlink()
            except OSError:
                pass

    if not dest.is_file():
        dest.write_bytes(data)
        try:
            os.chmod(dest, 0o644)
        except OSError:
            pass
        _chown_profile_path(dest)

    rel = f"assets/{subdir}/{fname}"
    return True, {"ok": True, "asset_rel": rel, "full_path": str(dest), "sha8": sha8}


def export_profile_zip(profile: dict) -> bytes:
    """Package profile.json + profile/assets/* into a portable ZIP archive (never includes passwords or local receipts)."""
    ensure_profile_dir()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("profile.json", json.dumps(profile, indent=2) + "\n")
        if PROFILE_ASSETS_DIR.is_dir():
            for root, _dirs, files in os.walk(PROFILE_ASSETS_DIR):
                for fn in sorted(files):
                    fp = Path(root) / fn
                    if not fp.is_file() or fp.name.startswith("."):
                        continue
                    arc = fp.relative_to(PROFILE_DIR).as_posix()
                    zf.write(fp, arcname=arc)
    return buf.getvalue()


def import_profile_archive(raw_bytes: bytes, filename: str = "") -> tuple[bool, dict]:
    """Import a .zip profile bundle (profile.json + assets/) OR a legacy .json profile file."""
    if not raw_bytes:
        return False, {"error": "Empty profile file."}
    ensure_profile_dir()

    if raw_bytes[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
                names = zf.namelist()
                prof_member = next((n for n in names if n == "profile.json" or n.endswith("/profile.json")), None)
                if not prof_member:
                    return False, {"error": "ZIP archive does not contain profile.json."}
                prefix = prof_member[:-len("profile.json")]
                parsed = json.loads(zf.read(prof_member).decode("utf-8"))
                # Safely extract assets/* into PROFILE_DIR/assets/
                extracted_assets = 0
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    rel = info.filename
                    if prefix and rel.startswith(prefix):
                        rel = rel[len(prefix):]
                    rel = rel.replace("\\", "/").lstrip("/")
                    if not rel.startswith("assets/"):
                        continue
                    if ".." in Path(rel).parts:
                        continue
                    dest = (PROFILE_DIR / rel).resolve()
                    try:
                        dest.relative_to(PROFILE_ASSETS_DIR.resolve())
                    except ValueError:
                        continue
                    if dest.suffix.lower() not in IMAGE_EXTS:
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(zf.read(info.filename))
                    try:
                        os.chmod(dest, 0o644)
                    except OSError:
                        pass
                    _chown_profile_path(dest)
                    extracted_assets += 1
        except Exception as exc:
            return False, {"error": f"Invalid profile ZIP: {exc}"}
        saved = save_profile(parsed, merge_existing=False)
        return True, {"ok": True, "profile": saved, "imported_assets": extracted_assets, "format": "zip"}

    # Fallback: legacy JSON profile
    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except Exception as exc:
        return False, {"error": f"Invalid profile JSON: {exc}"}
    norm = _normalize_profile_dict(parsed, existing=None)
    # Auto-import any local wallpaper/avatar paths that happen to exist on this machine
    imported_assets = 0
    for uname, ucfg in norm.get("users", {}).items():
        for field, kind in (("avatar_path", "avatar"), ("wallpaper_path", "wallpaper")):
            val = (ucfg.get(field) or "").strip()
            if val and not val.startswith("assets/") and os.path.isfile(val):
                ok_a, res_a = import_profile_asset(kind, uname, source_path=val)
                if ok_a:
                    ucfg[field] = res_a["asset_rel"]
                    imported_assets += 1
    saved = save_profile(norm, merge_existing=False)
    return True, {"ok": True, "profile": saved, "imported_assets": imported_assets, "format": "json"}


# --- Machine-Local Applied Receipts (excluded from exported ZIP) ---

def _load_receipts() -> dict:
    host = socket.gethostname()
    if not APPLIED_RECEIPTS_PATH.is_file():
        return {}
    try:
        all_r = json.loads(APPLIED_RECEIPTS_PATH.read_text(encoding="utf-8"))
        return dict(all_r.get(host) or {}) if isinstance(all_r, dict) else {}
    except Exception:
        return {}


def record_applied_receipt(key: str, fingerprint: str) -> None:
    if not key:
        return
    with _PROFILE_LOCK:
        ensure_profile_dir()
        host = socket.gethostname()
        all_r: dict = {}
        if APPLIED_RECEIPTS_PATH.is_file():
            try:
                loaded = json.loads(APPLIED_RECEIPTS_PATH.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    all_r = loaded
            except Exception:
                all_r = {}
        host_map = dict(all_r.get(host) or {})
        host_map[key] = {"fp": str(fingerprint), "at": datetime.now().isoformat(timespec="seconds")}
        all_r[host] = host_map
        try:
            tmp = PROFILE_DIR / ".applied_state.json.tmp"
            tmp.write_text(json.dumps(all_r, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp, APPLIED_RECEIPTS_PATH)
            _chown_profile_path(APPLIED_RECEIPTS_PATH)
        except OSError:
            pass


def _has_receipt(receipts: dict, key: str, fingerprint: str) -> bool:
    ent = receipts.get(key)
    return isinstance(ent, dict) and str(ent.get("fp")) == str(fingerprint)


def _record_step_receipt(step: dict) -> None:
    """Record a machine-local receipt when a queued step completes with exit code 0."""
    spec = step.get("_exec") or {}
    stype = spec.get("type") or ""
    if stype == "pin_apps_dock":
        fp = json.dumps({
            "pinned": sorted(spec.get("pinned_ids") or []),
            "term": bool(spec.get("include_terminal")),
            "rem": sorted(spec.get("remove_items") or []),
            "add_p": sorted(spec.get("add_paths") or []),
            "rep": bool(spec.get("replace_defaults")),
            "users": sorted(u.get("username", "") for u in (spec.get("users") or [])),
        }, sort_keys=True)
        record_applied_receipt("pin_apps_dock", hashlib.sha256(fp.encode()).hexdigest()[:12])
    elif stype == "apply_terminal_default_dir":
        fp = f"{spec.get('directory', '')}|{','.join(sorted(u.get('username', '') for u in (spec.get('users') or [])))}"
        record_applied_receipt("terminal_default_dir", fp)
    elif stype == "apply_shared_writable_dir":
        record_applied_receipt("shared_writable_dir", (spec.get("directory") or "").strip())
    elif stype == "set_default_browser_firefox":
        record_applied_receipt("default_browser_firefox", "1")
    elif stype in ("mac_user_task", "lin_user_task"):
        record_applied_receipt(f"user_task:{spec.get('username')}:{spec.get('task')}", "1")
    elif stype in ("mac_user_privacy", "lin_user_privacy"):
        opts = ",".join(sorted(spec.get("privacy_options") or []))
        record_applied_receipt(f"user_privacy:{spec.get('username')}", opts)
    elif stype == "unix_user_git_identity":
        record_applied_receipt(f"user_git:{spec.get('username')}", f"{spec.get('git_name', '')}|{spec.get('git_email', '')}")
    elif stype in ("mac_user_avatar", "lin_user_avatar"):
        record_applied_receipt(f"user_avatar:{spec.get('username')}", file_sha8(spec.get("avatar_path") or ""))
    elif stype in ("mac_user_wallpaper", "lin_user_wallpaper"):
        record_applied_receipt(f"user_wallpaper:{spec.get('username')}", file_sha8(spec.get("wallpaper_path") or ""))
    elif stype in ("mac_user_overrides", "lin_user_overrides"):
        ov_fp = json.dumps(sorted((spec.get("overrides") or {}).items()))
        record_applied_receipt(f"user_overrides:{spec.get('username')}", ov_fp)
    elif stype == "win_user_tasks":
        u = spec.get("username", "")
        for tid in (spec.get("tasks") or []):
            record_applied_receipt(f"user_task:{u}:{tid}", "1")
        if spec.get("privacy_options"):
            record_applied_receipt(f"user_privacy:{u}", ",".join(sorted(spec["privacy_options"])))
        if spec.get("git_name") or spec.get("git_email"):
            record_applied_receipt(f"user_git:{u}", f"{spec.get('git_name', '')}|{spec.get('git_email', '')}")
        if spec.get("avatar_path"):
            record_applied_receipt(f"user_avatar:{u}", file_sha8(spec["avatar_path"]))
        if spec.get("wallpaper_path"):
            record_applied_receipt(f"user_wallpaper:{u}", file_sha8(spec["wallpaper_path"]))
        if spec.get("tweak_overrides"):
            record_applied_receipt(f"user_overrides:{u}", json.dumps(sorted(spec["tweak_overrides"].items())))


def profile_to_plan_payload(profile: dict, catalog: list[dict], os_tweaks: list[dict]) -> dict:
    """Convert canonical v4 profile into a build_execution_plan() payload for the current OS."""
    valid_ids = {i["id"] for i in catalog}
    valid_tweaks = {t["id"] for t in os_tweaks}
    selected_ids = _map_canonical_to_os_ids(profile.get("selected_apps") or [], valid_ids)
    pinned_ids = _map_canonical_to_os_ids(profile.get("pinned_apps") or [], valid_ids)
    dc = profile.get("dock_config") or {}
    rem_items = list((dc.get("remove_items_by_os") or {}).get(OS_KEY) or [])
    add_paths = list((dc.get("add_paths_by_os") or {}).get(OS_KEY) or [])
    sys_tw = {k: bool(v) for k, v in (profile.get("system_tweaks") or {}).items() if k in valid_tweaks}
    return {
        "selected_ids": selected_ids,
        "pinned_ids": pinned_ids,
        "dock_config": {
            "enabled": bool(dc.get("enabled", False)),
            "add_terminal": bool(dc.get("add_terminal", False)),
            "remove_items": rem_items,
            "add_catalog_ids": pinned_ids,
            "add_paths": add_paths,
            "replace_defaults": bool(dc.get("replace_defaults", False)),
        },
        "terminal_default_dir": (profile.get("terminal_default_dir") or "").strip(),
        "shared_writable_dir": ((profile.get("shared_writable_dir_by_os") or {}).get(OS_KEY) or "").strip(),
        "snap_cleanup": dict(profile.get("snap_cleanup") or {}),
        "apply_system_tweaks": bool(profile.get("apply_system_tweaks", False)),
        "system_tweaks": sys_tw,
        "user_configs": dict(profile.get("users") or {}),
    }


def _check_dock_step_applied(spec: dict, dock_state: dict, receipts: dict) -> tuple[bool, str]:
    """Check whether the desired Dock / Taskbar configuration is already satisfied on this machine."""
    rem_items = [str(x).strip() for x in (spec.get("remove_items") or []) if str(x).strip()]
    pinned_ids = spec.get("pinned_ids") or []
    include_terminal = bool(spec.get("include_terminal", False))
    add_paths = [str(x).strip() for x in (spec.get("add_paths") or []) if str(x).strip()]
    replace_defaults = bool(spec.get("replace_defaults", False))
    users = spec.get("users") or []

    fp = hashlib.sha256(json.dumps({
        "pinned": sorted(pinned_ids),
        "term": include_terminal,
        "rem": sorted(rem_items),
        "add_p": sorted(add_paths),
        "rep": replace_defaults,
        "users": sorted(u.get("username", "") for u in users),
    }, sort_keys=True).encode()).hexdigest()[:12]

    if OS_KEY == "macos":
        # 1. Always inspect current user's live Dock directly!
        rem_norm = {os.path.basename(r.rstrip("/")).lower() for r in rem_items}
        cur_rem = [x["name"] for x in (dock_state.get("removable_items") or []) if x.get("in_current_dock") and x["id"].lower() in rem_norm]
        desired_add_paths: list[tuple[str, str]] = []
        if include_terminal:
            desired_add_paths.append(("Terminal", "/System/Applications/Utilities/Terminal.app"))
        for pid in pinned_ids:
            ap = (APP_PIN_TARGETS.get(pid) or {}).get("mac_app")
            if ap:
                desired_add_paths.append((Path(ap).stem, ap))
        for ap in add_paths:
            desired_add_paths.append((Path(ap).stem, ap))
        cur_dock_bases = {x["id"].lower() for x in (dock_state.get("removable_items") or []) if x.get("in_current_dock")}
        missing_add = [nm for nm, ap in desired_add_paths if os.path.basename(ap).lower() not in cur_dock_bases]
        issues = []
        if cur_rem:
            issues.append(f"{len(cur_rem)} to remove ({', '.join(cur_rem[:3])}{'…' if len(cur_rem) > 3 else ''})")
        if missing_add:
            issues.append(f"{len(missing_add)} to pin ({', '.join(missing_add[:3])}{'…' if len(missing_add) > 3 else ''})")
        if issues:
            return False, "; ".join(issues)
        # Current user's Dock matches! If there are other local users, verify via receipt (covers newly created users!)
        curr = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
        other_users = [u["username"] for u in users if u.get("username") and u["username"] != curr]
        if other_users and not _has_receipt(receipts, "pin_apps_dock", fp):
            return False, f"Needs applying for other user(s): {', '.join(other_users[:3])}"
        return True, "In sync"

    if OS_KEY == "linux":
        rem_set = set(rem_items)
        cur_rem = [x["name"] for x in (dock_state.get("removable_items") or []) if x.get("in_current_dock") and x["id"] in rem_set]
        add_map = {x["id"]: x for x in (dock_state.get("addable_items") or [])}
        missing_add = []
        if include_terminal and not (add_map.get("__terminal__") or {}).get("in_current_dock"):
            missing_add.append("Terminal")
        for pid in pinned_ids:
            if not (add_map.get(pid) or {}).get("in_current_dock"):
                missing_add.append((add_map.get(pid) or {}).get("name") or pid)
        if cur_rem or missing_add:
            parts = []
            if cur_rem:
                parts.append(f"{len(cur_rem)} to remove")
            if missing_add:
                parts.append(f"{len(missing_add)} to pin")
            return False, "; ".join(parts)
        return _has_receipt(receipts, "pin_apps_dock", fp), "In sync"

    # Windows
    xml_ok = Path(r"C:\Users\Default\AppData\Local\Microsoft\Windows\Shell\LayoutModification.xml").exists()
    if xml_ok and _has_receipt(receipts, "pin_apps_dock", fp):
        return True, "In sync"
    return False, "Taskbar layout pending"


def compute_profile_diff(
    profile: dict,
    sys_info: dict,
    catalog: list[dict],
    os_tweaks: list[dict],
    dock_state: dict,
    users: list[dict],
    snaps: dict,
) -> dict:
    """Compare desired profile against live system state and return exact pending diffs."""
    payload = profile_to_plan_payload(profile, catalog, os_tweaks)
    all_steps = build_execution_plan(payload, catalog, users)
    receipts = _load_receipts()

    cat_by_id = {i["id"]: i for i in catalog}
    tweak_by_id = {t["id"]: t for t in os_tweaks}
    user_by_name = {u["username"]: u for u in users}

    pending_items: list[dict] = []
    step_statuses: dict[str, dict] = {}
    applied_count = 0

    for s in all_steps:
        sid = s["id"]
        spec = s.get("_exec") or {}
        stype = spec.get("type") or ""
        meta = s.get("remove_meta") or {}
        kind = meta.get("kind") or ""

        is_applied = False
        detail = "Pending"

        if kind == "catalog":
            ci = cat_by_id.get(sid)
            is_applied = bool(ci and ci.get("installed"))
            detail = "Installed" if is_applied else "Not installed"
        elif kind in ("snap_cleanup", "snap_pre_firefox", "snap_backup"):
            is_applied = not bool(snaps.get("snap_present"))
            detail = "Snap removed" if is_applied else "Snap present"
        elif kind == "system_tweaks":
            desired_tw = spec.get("tweaks") or {}
            diff_names = []
            for tid, want in desired_tw.items():
                if tid == "default_browser_firefox":
                    continue
                tw = tweak_by_id.get(tid)
                if tw and bool(tw.get("current_state")) != bool(want):
                    diff_names.append(tw["name"])
            is_applied = len(diff_names) == 0
            detail = "All tweaks in sync" if is_applied else f"{len(diff_names)} differ: {', '.join(diff_names[:2])}{'…' if len(diff_names) > 2 else ''}"
        elif kind == "default_browser_firefox":
            is_applied = _has_receipt(receipts, "default_browser_firefox", "1")
            detail = "Configured" if is_applied else "Not configured"
        elif kind == "dock_config":
            is_applied, detail = _check_dock_step_applied(spec, dock_state, receipts)
        elif kind == "terminal_default_dir":
            tdir = spec.get("directory") or ""
            fp = f"{tdir}|{','.join(sorted(u.get('username', '') for u in (spec.get('users') or [])))}"
            is_applied = _has_receipt(receipts, "terminal_default_dir", fp)
            detail = f"Configured ({tdir})" if is_applied else f"Set to {tdir}"
        elif kind == "shared_writable_dir":
            sdir = (spec.get("directory") or "").strip()
            is_applied = _has_receipt(receipts, "shared_writable_dir", sdir)
            detail = f"Configured & sanitized ({sdir})" if is_applied else f"Share & sanitize {sdir}"
        elif kind == "user_task":
            u, tid = meta.get("username", ""), meta.get("task", "")
            is_applied = _has_receipt(receipts, f"user_task:{u}:{tid}", "1")
            detail = "Applied" if is_applied else "Not run yet"
        elif kind == "user_privacy":
            u = meta.get("username", "")
            opts_fp = ",".join(sorted(spec.get("privacy_options") or []))
            is_applied = _has_receipt(receipts, f"user_privacy:{u}", opts_fp)
            detail = "Applied" if is_applied else "Pending"
        elif kind == "user_git":
            u = meta.get("username", "")
            want_n = (spec.get("git_name") or "").strip()
            want_e = (spec.get("git_email") or "").strip()
            uinfo = user_by_name.get(u) or {}
            gcfg = Path(uinfo.get("home") or "") / ".gitconfig"
            if gcfg.is_file():
                try:
                    txt = gcfg.read_text(encoding="utf-8", errors="replace")
                    n_ok = (not want_n) or (want_n in txt)
                    e_ok = (not want_e) or (want_e in txt)
                    is_applied = n_ok and e_ok
                except OSError:
                    is_applied = _has_receipt(receipts, f"user_git:{u}", f"{want_n}|{want_e}")
            else:
                is_applied = _has_receipt(receipts, f"user_git:{u}", f"{want_n}|{want_e}")
            detail = "Configured" if is_applied else "Pending"
        elif kind == "user_wallpaper":
            u = meta.get("username", "")
            wp = spec.get("wallpaper_path") or ""
            sha = file_sha8(wp)
            uinfo = user_by_name.get(u) or {}
            # Live check if current user's Pictures folder already has crossos_wallpaper_<sha>*
            pdir = Path(uinfo.get("home") or "") / "Pictures"
            live_hit = bool(sha and pdir.is_dir() and any(pdir.glob(f"crossos_wallpaper_{sha}*")))
            is_applied = bool(sha and (live_hit or _has_receipt(receipts, f"user_wallpaper:{u}", sha)))
            detail = "Applied" if is_applied else ("File missing" if not sha else "Not applied")
        elif kind == "user_avatar":
            u = meta.get("username", "")
            av = spec.get("avatar_path") or ""
            sha = file_sha8(av)
            is_applied = bool(sha and _has_receipt(receipts, f"user_avatar:{u}", sha))
            detail = "Applied" if is_applied else ("File missing" if not sha else "Not applied")
        elif kind == "user_overrides":
            u = meta.get("username", "")
            ov_fp = json.dumps(sorted((spec.get("overrides") or spec.get("tweak_overrides") or {}).items()))
            is_applied = _has_receipt(receipts, f"user_overrides:{u}", ov_fp)
            detail = "Applied" if is_applied else "Pending"

        step_statuses[sid] = {"status": "applied" if is_applied else "pending", "detail": detail}
        if is_applied:
            applied_count += 1
        else:
            pending_items.append({
                "id": sid,
                "title": s["title"],
                "category": s.get("category", ""),
                "target": s.get("target", "System"),
                "detail": detail,
                "remove_meta": meta,
                "needs_admin": bool(s.get("needs_admin", True)),
            })

    # Detect profile users that don't exist on this PC yet
    existing_names = {u["username"] for u in users}
    missing_users = []
    for uname, ucfg in (profile.get("users") or {}).items():
        if uname not in existing_names:
            missing_users.append(dict(ucfg))

    return {
        "total_desired": len(all_steps),
        "applied_count": applied_count,
        "pending_count": len(pending_items),
        "pending_step_ids": [p["id"] for p in pending_items],
        "pending_items": pending_items,
        "step_statuses": step_statuses,
        "missing_users": missing_users,
    }


class JobRunner:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.running = False
        self.cancel_requested = False
        self.steps: list[dict] = []
        self.logs: list[str] = []
        self.subscribers: list[queue.Queue] = []
        self._active_proc: subprocess.Popen | None = None
        self._inhibitor = SleepInhibitor()
        self.current_log_file: str = ""
        self._log_fh = None
        self.post_action: str = "none"
        self.power_only_on_success: bool = False
        self.power_countdown: dict | None = None
        self._power_cancel_event = threading.Event()
        self._sys_meta: dict = {}
        self.finished_at: int | None = None
        self.total_duration_s: float | None = None

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=500)
        with self._lock:
            self.subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self.subscribers:
                self.subscribers.remove(q)

    def emit(self, event_type: str, data: dict) -> None:
        msg = {"event": event_type, "data": data}
        with self._lock:
            dead = []
            for q in self.subscribers:
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                self.subscribers.remove(q)

    def _open_run_log(self, sys_info: dict, step_count: int) -> str:
        logs_dir = ensure_logs_dir()
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        candidate = logs_dir / f"crossos_run_{ts}.log"
        suffix = 1
        while candidate.exists():
            candidate = logs_dir / f"crossos_run_{ts}_{suffix}.log"
            suffix += 1
        fh = candidate.open("w", encoding="utf-8", errors="replace", buffering=1)
        header_lines = [
            "========================================================================",
            f"CrossOS Setup Run Log  (Control Center v{APP_VERSION})",
            f"Started:      {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"OS:           {sys_info.get('os_pretty', OS_KEY)} ({sys_info.get('arch', '')})",
            f"GPU:          {sys_info.get('gpu', '')}",
            f"Admin User:   {sys_info.get('current_user', '')}",
            f"Steps:        {step_count}",
            f"Post-Action:  {self.post_action} (only_on_success={self.power_only_on_success})",
            "========================================================================",
            "",
        ]
        fh.write("\n".join(header_lines))
        fh.flush()
        with self._lock:
            self._log_fh = fh
            self.current_log_file = str(candidate)
        return str(candidate)

    def _close_run_log(self, summary_lines: list[str] | None = None) -> None:
        with self._lock:
            fh = self._log_fh
            self._log_fh = None
        if fh is not None:
            try:
                if summary_lines:
                    fh.write("\n" + "\n".join(summary_lines) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            except Exception:
                pass
            try:
                fh.close()
            except Exception:
                pass

    def log(self, line: str, step_id: str = "") -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        entry = f"[{ts}] {line}"
        with self._lock:
            self.logs.append(entry)
            if len(self.logs) > 8000:
                self.logs = self.logs[-6000:]
            fh = self._log_fh
        if fh is not None:
            try:
                fh.write(entry + "\n")
                fh.flush()
            except Exception:
                pass
        self.emit("log", {"line": entry, "step_id": step_id})

    def set_power_config(self, action: str, only_on_success: bool | None = None) -> tuple[bool, str]:
        act = (action or "none").strip().lower()
        if act not in VALID_POWER_ACTIONS:
            return False, f"Invalid power action '{action}'. Use none, standby, or shutdown."
        with self._lock:
            self.post_action = act
            if only_on_success is not None:
                self.power_only_on_success = bool(only_on_success)
            if act == "none" and self.power_countdown is not None:
                self._power_cancel_event.set()
        self.emit("power_config", {
            "post_action": self.post_action,
            "power_only_on_success": self.power_only_on_success,
        })
        if self.running:
            self.log(f"Post-run power action updated to: {self.post_action} (only_on_success={self.power_only_on_success})")
        return True, "Updated"

    def cancel_power_action(self) -> None:
        self._power_cancel_event.set()
        with self._lock:
            self.power_countdown = None
        self.emit("power_cancelled", {"message": "Post-run power action cancelled by user."})
        self.log("Post-run power action cancelled by user.")

    def get_state(self) -> dict:
        with self._lock:
            public_steps = [{k: v for k, v in s.items() if k != "_exec"} for s in self.steps]
            return {
                "running": self.running,
                "cancel_requested": self.cancel_requested,
                "steps": public_steps,
                "log_count": len(self.logs),
                "current_log_file": self.current_log_file,
                "current_log_name": Path(self.current_log_file).name if self.current_log_file else "",
                "post_action": self.post_action,
                "power_only_on_success": self.power_only_on_success,
                "power_countdown": self.power_countdown,
                "finished_at": self.finished_at,
                "total_duration_s": self.total_duration_s,
            }

    def start_plan(
        self,
        steps: list[dict],
        sys_info: dict | None = None,
        post_action: str | None = None,
        power_only_on_success: bool | None = None,
    ) -> tuple[bool, str]:
        with self._lock:
            if self.running:
                return False, "A setup job is already running."
            if post_action is not None:
                act = post_action.strip().lower()
                if act in VALID_POWER_ACTIONS:
                    self.post_action = act
            if power_only_on_success is not None:
                self.power_only_on_success = bool(power_only_on_success)
            self.running = True
            self.cancel_requested = False
            self.power_countdown = None
            self.finished_at = None
            self.total_duration_s = None
            self._power_cancel_event.clear()
            self._sys_meta = dict(sys_info or {})
            self.logs = []
            self.steps = []
            for s in steps:
                copy_s = dict(s)
                copy_s["status"] = "queued"
                copy_s["exit_code"] = None
                copy_s["duration_s"] = None
                self.steps.append(copy_s)

        t = threading.Thread(target=self._run_worker, daemon=True)
        t.start()
        return True, "Started"

    def retry_failed(
        self,
        sys_info: dict | None = None,
        post_action: str | None = None,
        power_only_on_success: bool | None = None,
    ) -> tuple[bool, str]:
        with self._lock:
            if self.running:
                return False, "A setup job is already running."
            failed_steps = [dict(s) for s in self.steps if s.get("status") in ("failed", "cancelled")]
            if not failed_steps:
                return False, "No failed steps to retry."
        return self.start_plan(
            failed_steps,
            sys_info=sys_info,
            post_action=post_action,
            power_only_on_success=power_only_on_success,
        )

    def cancel(self) -> None:
        with self._lock:
            self.cancel_requested = True
            proc = self._active_proc
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass
        self.log("Cancellation requested by user.")

    def _run_subprocess(self, cmd, step_id: str, env=None, shell: bool = False, cwd: str | None = None) -> int:
        run_env = os.environ.copy()
        if env:
            run_env.update(env)
        if OS_KEY == "macos":
            run_env.pop("HOMEBREW_ASK", None)
            run_env["HOMEBREW_NO_ASK"] = "1"
            run_env["HOMEBREW_NO_ENV_HINTS"] = "1"
            run_env["NONINTERACTIVE"] = "1"
            run_env["HOMEBREW_FORCE_BREWED_CURL"] = "1"
            if MAC_SUDO.is_cached():
                askpass = MAC_SUDO.get_askpass_path()
                if askpass:
                    run_env["SUDO_ASKPASS"] = askpass
                    shim_dir = MAC_SUDO.get_sudo_shim_dir()
                    if shim_dir and shim_dir not in run_env.get("PATH", ""):
                        run_env["PATH"] = f"{shim_dir}:{run_env.get('PATH', '')}"
                    # Ensure direct `sudo ...` invocations in subcommands use -A when SUDO_ASKPASS is set
                    if isinstance(cmd, list) and cmd and cmd[0] == "sudo" and not any(f in cmd for f in ("-A", "-S", "-n")):
                        cmd = ["/usr/bin/sudo", "-A"] + cmd[1:]
        elif OS_KEY == "linux":
            run_env["DEBIAN_FRONTEND"] = "noninteractive"

        kwargs = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "env": run_env,
            "shell": shell,
            "cwd": cwd or str(REPO_ROOT),
        }
        if OS_KEY == "windows":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        proc = subprocess.Popen(cmd, **kwargs)
        with self._lock:
            self._active_proc = proc

        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.rstrip("\r\n")
            if line:
                self.log(line, step_id)

        rc = proc.wait()
        with self._lock:
            self._active_proc = None
        return rc

    def _execute_step(self, step: dict) -> int:
        spec = step["_exec"]
        stype = spec["type"]
        sid = step["id"]

        if stype == "script":
            path = spec["path"]
            if OS_KEY == "windows":
                return self._run_subprocess(["cmd", "/c", path], sid, cwd=str(Path(path).parent))
            if OS_KEY == "macos" and get_brew_user() and "install_app_" in path:
                return self._run_subprocess(["sudo", "-u", get_brew_user(), "bash", path], sid, cwd=str(Path(path).parent))
            return self._run_subprocess(["bash", path], sid, cwd=str(Path(path).parent))

        if stype == "cmd":
            return self._run_subprocess(spec["command"], sid, shell=True)

        if stype == "bash":
            return self._run_subprocess(["bash", "-c", spec["command"]], sid)

        if stype == "winget":
            wg = get_winget_exe()
            pkg_id = spec["id"]
            base_args = [wg, "install", f"--id={pkg_id}", "-e", "--silent", "--accept-package-agreements", "--accept-source-agreements", "--source", "winget"]
            args = base_args + (["--scope", "machine"] if spec.get("scope_machine", True) else [])
            rc = self._run_subprocess(args, sid)
            # Winget returns -1978335189 (0x8A15002B) when already installed & up-to-date
            if rc in (0, -1978335189, 2316632107):
                return 0
            # Check if installed despite non-zero, or retry without --scope machine
            chk_rc, _, _ = run_quick([wg, "list", f"--id={pkg_id}", "-e"], timeout=15)
            if chk_rc == 0:
                return 0
            if spec.get("scope_machine", True):
                self.log(f"Retrying {pkg_id} with default installer scope...", sid)
                rc2 = self._run_subprocess(base_args, sid)
                if rc2 in (0, -1978335189, 2316632107):
                    return 0
                return rc2
            return rc

        if stype == "win_system_settings":
            cmds = [
                'reg add HKEY_LOCAL_MACHINE\\SOFTWARE\\Policies\\Microsoft\\Windows\\Appx /f /t REG_DWORD /v "AllowDevelopmentWithoutDevLicense" /d 1',
                'reg add HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Control\\FileSystem /f /t REG_DWORD /v "LongPathsEnabled" /d 1',
                'reg add "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\Advanced" /v "HideFileExt" /t REG_DWORD /d 0 /f',
                'reg add "HKEY_LOCAL_MACHINE\\SOFTWARE\\Policies\\Microsoft\\Windows\\Explorer" /v "ShowRunasDifferentuserinStart" /t REG_DWORD /d 1 /f',
                'reg add "HKEY_CLASSES_ROOT\\*\\shell\\runasuser" /v "Extended" /t REG_SZ /d "" /f',
                'reg add "HKEY_CLASSES_ROOT\\*\\shell\\runasuser" /v "SuppressionPolicy" /t REG_DWORD /d 0x00000040 /f',
                'powercfg /change standby-timeout-ac 480',
                'powercfg /change monitor-timeout-ac 60',
            ]
            for c in cmds:
                rc = self._run_subprocess(c, sid, shell=True)
                if rc != 0:
                    return rc
            return 0

        if stype == "win_system_debloat":
            ps_script = r"""
reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\CloudContent" /f /t REG_DWORD /v "DisableWindowsConsumerFeatures" /d 1 | Out-Null
reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\CloudContent" /f /t REG_DWORD /v "DisableSoftLanding" /d 1 | Out-Null
$bloat = @('Clipchamp.Clipchamp','Microsoft.BingNews','Microsoft.BingSearch','Microsoft.BingWeather','Microsoft.Copilot','Microsoft.GamingApp','Microsoft.GetHelp','Microsoft.Getstarted','Microsoft.MicrosoftOfficeHub','Microsoft.MicrosoftSolitaireCollection','Microsoft.MicrosoftStickyNotes','Microsoft.OutlookForWindows','Microsoft.Paint','Microsoft.People','Microsoft.PowerAutomateDesktop','Microsoft.StartExperiencesApp','Microsoft.Todos','Microsoft.WindowsCamera','Microsoft.WindowsFeedbackHub','Microsoft.Xbox.TCUI','Microsoft.XboxApp','Microsoft.XboxGameOverlay','Microsoft.XboxGamingOverlay','Microsoft.XboxIdentityProvider','Microsoft.XboxSpeechToTextOverlay','Microsoft.YourPhone','Microsoft.ZuneMusic','Microsoft.ZuneVideo','MicrosoftCorporationII.QuickAssist','MicrosoftTeams','MSTeams','MicrosoftWindows.Client.WebExperience')
Get-AppxProvisionedPackage -Online | Where-Object { $n = $_.DisplayName; $bloat | Where-Object { $n -like ('*' + $_ + '*') } } | ForEach-Object {
    Write-Host ('Removing provisioned package: ' + $_.DisplayName)
    Remove-AppxProvisionedPackage -Online -PackageName $_.PackageName -ErrorAction SilentlyContinue | Out-Null
}
reg load HKU\CrossOSDefaultUser "C:\Users\Default\NTUSER.DAT" 2>$null
if ($LASTEXITCODE -eq 0) {
    reg delete "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\Run" /v "OneDriveSetup" /f 2>$null | Out-Null
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\GameDVR" /f /t REG_DWORD /v "AppCaptureEnabled" /d 0 | Out-Null
    reg add "HKU\CrossOSDefaultUser\System\GameConfigStore" /f /t REG_DWORD /v "GameDVR_Enabled" /d 0 | Out-Null
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager" /f /t REG_DWORD /v "SilentInstalledAppsEnabled" /d 0 | Out-Null
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager" /f /t REG_DWORD /v "PreInstalledAppsEnabled" /d 0 | Out-Null
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager" /f /t REG_DWORD /v "OemPreInstalledAppsEnabled" /d 0 | Out-Null
    reg add "HKU\CrossOSDefaultUser\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced" /f /t REG_DWORD /v "HideFileExt" /d 0 | Out-Null
    reg unload HKU\CrossOSDefaultUser 2>$null | Out-Null
}
Write-Host 'System-wide Windows debloat completed.'
"""
            return self._run_subprocess(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script], sid)

        if stype == "win_python_all":
            wg = get_winget_exe()
            for ver in ("3.8", "3.9", "3.10", "3.11", "3.12", "3.13", "3.14"):
                if self.cancel_requested:
                    return 1
                self.log(f"Installing Python {ver}...", sid)
                self._run_subprocess([wg, "install", f"--id=Python.Python.{ver}", "-e", "--silent", "--accept-package-agreements", "--accept-source-agreements", "--scope", "machine", "--source", "winget"], sid)
            if not os.path.exists(r"C:\Windows\python3.exe") and os.path.exists(r"C:\Windows\py.exe"):
                self._run_subprocess(r'mklink C:\Windows\python3.exe C:\Windows\py.exe', sid, shell=True)
            return 0

        if stype == "brew_formula":
            brew = get_brew_exe()
            brew_user = get_brew_user()
            prefix = ["sudo", "-u", brew_user] if brew_user else []
            return self._run_subprocess(prefix + [brew, "install", "--formula"] + spec["packages"], sid)

        if stype == "brew_cask":
            brew = get_brew_exe()
            brew_user = get_brew_user()
            prefix = ["sudo", "-u", brew_user] if brew_user else []
            token = spec["token"]
            app_path = spec.get("app_path", "")
            chk_rc, _, _ = run_quick(prefix + [brew, "list", "--cask", token], timeout=10)
            if chk_rc == 0:
                return self._run_subprocess(prefix + [brew, "upgrade", "--cask", token], sid)
            if app_path and os.path.isdir(app_path):
                return self._run_subprocess(prefix + [brew, "install", "--cask", "--force", token], sid)
            return self._run_subprocess(prefix + [brew, "install", "--cask", token], sid)

        if stype == "mac_python_all":
            brew = get_brew_exe()
            brew_user = get_brew_user()
            prefix = ["sudo", "-u", brew_user] if brew_user else []
            self._run_subprocess(prefix + [brew, "install", "--formula", "python@3.10"], sid)
            rc = self._run_subprocess(prefix + [brew, "install", "--formula", "python@3.11", "python@3.12", "python@3.13", "python@3.14", "python3"], sid)
            bprefix = "/opt/homebrew/bin" if platform.machine().lower() in ("arm64", "aarch64") else "/usr/local/bin"
            if os.path.exists(f"{bprefix}/python3") and not os.path.exists(f"{bprefix}/python"):
                self._run_subprocess(["sudo", "ln", "-s", f"{bprefix}/python3", f"{bprefix}/python"], sid)
            return rc

        if stype == "mac_git_stack":
            brew = get_brew_exe()
            brew_user = get_brew_user()
            prefix = ["sudo", "-u", brew_user] if brew_user else []
            rc = self._run_subprocess(prefix + [brew, "install", "--formula", "wget", "curl", "git-xet", "git-lfs", "gh"], sid)
            self._run_subprocess(["sudo", "git", "config", "--system", "core.autocrlf", "input"], sid)
            self._run_subprocess(["sudo", "git", "lfs", "install", "--system"], sid)
            self._run_subprocess(prefix + ["git", "xet", "install"], sid)
            return rc

        if stype == "mac_mpv":
            return self._execute_step({"id": sid, "_exec": {"type": "brew_formula", "packages": ["mpv"]}})

        if stype == "mac_veracrypt":
            brew = get_brew_exe()
            brew_user = get_brew_user()
            prefix = ["sudo", "-u", brew_user] if brew_user else []
            chk_rc, _, _ = run_quick(prefix + [brew, "list", "--cask", "veracrypt"], timeout=10)
            if chk_rc == 0:
                return self._run_subprocess(prefix + [brew, "upgrade", "--cask", "veracrypt"], sid)
            return self._execute_step({"id": sid, "_exec": {"type": "brew_cask", "token": "veracrypt-fuse-t", "app_path": "/Applications/VeraCrypt.app"}})

        if stype == "lin_snap_backup":
            bdir = spec["backup_dir"]
            cmd = f"""
set -e
mkdir -p "{bdir}"
chmod 0755 "{bdir}"
for d in /home/*/snap /root/snap; do
    if [ -d "$d" ]; then
        u="$(basename "$(dirname "$d")")"
        echo "Backing up $d -> {bdir}/$u"
        cp -a "$d" "{bdir}/$u"
    fi
done
echo "Snap user data backup saved to {bdir}"
"""
            return self._run_subprocess(["bash", "-c", cmd], sid)

        if stype == "lin_snap_purge":
            del_user = "1" if spec.get("delete_user_data", True) else "0"
            cmd = f"""
export DEBIAN_FRONTEND=noninteractive
if command -v snap >/dev/null 2>&1; then
    echo "Removing installed snap packages..."
    for pass in 1 2 3 4; do
        snaps=$(snap list 2>/dev/null | awk 'NR>1 {{print $1}}' | grep -Ev '^(bare|core|core[0-9]+|snapd)$' || true)
        [ -z "$snaps" ] && break
        for s in $snaps; do
            echo "  snap remove --purge $s"
            snap remove --purge "$s" || true
        done
    done
    for base in $(snap list 2>/dev/null | awk 'NR>1 {{print $1}}' | grep -Ev '^snapd$' || true); do
        echo "  snap remove --purge $base"
        snap remove --purge "$base" || true
    done
    snap remove --purge snapd 2>/dev/null || true
fi

echo "Stopping and disabling snapd services..."
systemctl stop snapd.socket snapd.service snapd.seeded.service 2>/dev/null || true
systemctl disable snapd.socket snapd.service snapd.seeded.service 2>/dev/null || true
systemctl mask snapd.service snapd.socket 2>/dev/null || true

echo "Purging snapd package..."
apt-get purge -y snapd gnome-software-plugin-snap 2>/dev/null || apt-get purge -y snapd || true
apt-get autoremove -y || true

echo "Removing snap system directories..."
rm -rf /snap /var/snap /var/lib/snapd /var/cache/snapd /usr/lib/snapd /etc/snapd

if [ "{del_user}" = "1" ]; then
    echo "Removing per-user ~/snap directories..."
    rm -rf /home/*/snap /root/snap
fi

echo "Pinning apt to block future snapd reinstallation..."
cat > /etc/apt/preferences.d/nosnap.pref << 'EOF'
Package: snapd
Pin: release a=*
Pin-Priority: -10
EOF
apt-get update || true
echo "Snap completely removed and blocked."
"""
            return self._run_subprocess(["bash", "-c", cmd], sid)

        if stype == "apply_system_tweaks":
            return self._execute_system_tweaks(spec.get("tweaks") or {}, sid)

        if stype == "pin_apps_dock":
            return self._execute_pin_apps_dock(spec, sid)

        if stype == "apply_terminal_default_dir":
            return self._execute_terminal_default_dir(spec, sid)

        if stype == "apply_shared_writable_dir":
            return self._execute_shared_writable_dir(spec, sid)

        if stype == "set_default_browser_firefox":
            return self._execute_default_browser_firefox(spec, sid)

        if stype == "unix_user_git_identity":
            uname = spec["username"]
            rc = 0
            if spec.get("git_name"):
                rc = self._run_subprocess(["sudo", "-H", "-u", uname, "git", "config", "--global", "user.name", spec["git_name"]], sid) or rc
            if spec.get("git_email"):
                rc = self._run_subprocess(["sudo", "-H", "-u", uname, "git", "config", "--global", "user.email", spec["git_email"]], sid) or rc
            return rc

        if stype == "lin_user_task":
            uname = spec["username"]
            task = spec["task"]
            if task == "user_dev_install":
                script = str(REPO_ROOT / "lin" / "user_dev_install.sh")
                return self._run_subprocess(["sudo", "-H", "-u", uname, "bash", script], sid)
            return 0

        if stype == "lin_user_privacy":
            uname = spec["username"]
            home = spec["home"]
            opts = set(spec.get("privacy_options") or [])
            lines = ["set -e", f'mkdir -p "{home}/.config"']
            if "lin_skip_welcome_tour" in opts:
                lines.extend([
                    f'printf "yes\\n" > "{home}/.config/gnome-initial-setup-done"',
                    f'chown "{uname}:{uname}" "{home}/.config/gnome-initial-setup-done" 2>/dev/null || chown "{uname}" "{home}/.config/gnome-initial-setup-done"',
                    f'mkdir -p "{home}/.config/autostart"',
                    f'printf "[Desktop Entry]\\nHidden=true\\n" > "{home}/.config/autostart/ubuntu-report.desktop"',
                    f'chown -R "{uname}:{uname}" "{home}/.config/autostart" 2>/dev/null || true',
                    f'echo "Skipped GNOME/Linux first-login welcome tour for {uname}"',
                ])
            if "lin_disable_telemetry" in opts:
                lines.extend([
                    f'command -v ubuntu-report >/dev/null 2>&1 && sudo -H -u "{uname}" ubuntu-report -f send no 2>/dev/null || true',
                    f'if command -v gsettings >/dev/null 2>&1; then',
                    f'  sudo -H -u "{uname}" dbus-launch gsettings set org.gnome.desktop.privacy report-technical-problems false 2>/dev/null || true',
                    f'  sudo -H -u "{uname}" dbus-launch gsettings set org.gnome.desktop.privacy send-software-usage-stats false 2>/dev/null || true',
                    f'fi',
                    f'KWC=$(command -v kwriteconfig6 || command -v kwriteconfig5 || true)',
                    f'if [ -n "$KWC" ]; then',
                    f'  sudo -H -u "{uname}" "$KWC" --file "{home}/.config/PlasmaUserFeedback" --group Global --key FeedbackLevel 0',
                    f'fi',
                    f'echo "Disabled Linux telemetry/feedback for {uname}"',
                ])
            if "lin_disable_location_recent" in opts:
                lines.extend([
                    f'if command -v gsettings >/dev/null 2>&1; then',
                    f'  sudo -H -u "{uname}" dbus-launch gsettings set org.gnome.system.location enabled false 2>/dev/null || true',
                    f'  sudo -H -u "{uname}" dbus-launch gsettings set org.gnome.desktop.privacy remember-recent-files false 2>/dev/null || true',
                    f'  sudo -H -u "{uname}" dbus-launch gsettings set org.gnome.desktop.privacy remove-old-temp-files true 2>/dev/null || true',
                    f'fi',
                    f'echo "Disabled Linux location & recent-files tracking for {uname}"',
                ])
            return self._run_subprocess(["bash", "-c", "\n".join(lines)], sid)

        if stype == "lin_user_avatar":
            uname = spec["username"]
            home = spec["home"]
            apath = spec["avatar_path"]
            if not os.path.isfile(apath):
                self.log(f"Error: User picture file not found: {apath}", sid)
                return 1
            cmd = f"""
set -e
mkdir -p /var/lib/AccountsService/icons /var/lib/AccountsService/users
cp -f "$CROSSOS_AV" "/var/lib/AccountsService/icons/{uname}"
chmod 0644 "/var/lib/AccountsService/icons/{uname}"
if [ -d "{home}" ]; then
    cp -f "$CROSSOS_AV" "{home}/.face"
    chown "{uname}:{uname}" "{home}/.face" 2>/dev/null || chown "{uname}" "{home}/.face"
    chmod 0644 "{home}/.face"
fi
UF="/var/lib/AccountsService/users/{uname}"
if [ -f "$UF" ]; then
    if grep -q '^Icon=' "$UF"; then
        sed -i "s|^Icon=.*|Icon=/var/lib/AccountsService/icons/{uname}|" "$UF"
    else
        printf "\\nIcon=/var/lib/AccountsService/icons/{uname}\\n" >> "$UF"
    fi
else
    printf "[User]\\nIcon=/var/lib/AccountsService/icons/{uname}\\nSystemAccount=false\\n" > "$UF"
fi
chmod 0644 "$UF"
echo "User picture set for {uname}: /var/lib/AccountsService/icons/{uname}"
"""
            return self._run_subprocess(["bash", "-c", cmd], sid, env={"CROSSOS_AV": apath})

        if stype == "lin_user_wallpaper":
            uname = spec["username"]
            home = spec["home"]
            wpath = spec["wallpaper_path"]
            if not os.path.isfile(wpath):
                self.log(f"Error: Wallpaper file not found: {wpath}", sid)
                return 1
            if shutil.which("kwriteconfig6") or shutil.which("kwriteconfig5"):
                script = str(REPO_ROOT / "lin" / "settings" / "adminset_user_wallpaper.sh")
                return self._run_subprocess(["bash", script, uname, wpath], sid)
            # GNOME fallback
            cmd = f"""
set -e
WDIR="{home}/.local/share/wallpapers"
mkdir -p "$WDIR"
EXT="${{CROSSOS_WP##*.}}"
DEST="$WDIR/crossos_wallpaper.$EXT"
cp -f "$CROSSOS_WP" "$DEST"
chown -R "{uname}:{uname}" "$WDIR"
if command -v gsettings >/dev/null 2>&1; then
    sudo -H -u "{uname}" dbus-launch gsettings set org.gnome.desktop.background picture-uri "file://$DEST" 2>/dev/null || true
    sudo -H -u "{uname}" dbus-launch gsettings set org.gnome.desktop.background picture-uri-dark "file://$DEST" 2>/dev/null || true
fi
echo "Wallpaper copied and set for {uname}: $DEST"
"""
            return self._run_subprocess(["bash", "-c", cmd], sid, env={"CROSSOS_WP": wpath})

        if stype == "lin_user_overrides":
            uname = spec["username"]
            home = spec["home"]
            overrides = spec.get("overrides") or {}
            rc = 0
            for tid, mode in overrides.items():
                enabled = (mode == "enable")
                if tid == "lin_win_switcher":
                    layout = "thumbnail_grid" if enabled else "sidebar"
                    cmd = f"""
KWC=$(command -v kwriteconfig6 || command -v kwriteconfig5 || true)
if [ -n "$KWC" ]; then
    sudo -H -u "{uname}" mkdir -p "{home}/.config"
    sudo -H -u "{uname}" "$KWC" --file "{home}/.config/kwinrc" --group TabBox --key LayoutName "{layout}"
fi
if command -v gsettings >/dev/null 2>&1; then
    if [ "{'1' if enabled else '0'}" = "1" ]; then
        sudo -H -u "{uname}" dbus-launch gsettings set org.gnome.desktop.wm.keybindings switch-windows "['<Alt>Tab']" 2>/dev/null || true
        sudo -H -u "{uname}" dbus-launch gsettings set org.gnome.desktop.wm.keybindings switch-windows-backward "['<Shift><Alt>Tab']" 2>/dev/null || true
        sudo -H -u "{uname}" dbus-launch gsettings set org.gnome.desktop.wm.keybindings switch-applications "['<Super>Tab']" 2>/dev/null || true
    else
        sudo -H -u "{uname}" dbus-launch gsettings reset org.gnome.desktop.wm.keybindings switch-windows 2>/dev/null || true
        sudo -H -u "{uname}" dbus-launch gsettings reset org.gnome.desktop.wm.keybindings switch-windows-backward 2>/dev/null || true
        sudo -H -u "{uname}" dbus-launch gsettings reset org.gnome.desktop.wm.keybindings switch-applications 2>/dev/null || true
    fi
fi
echo "Applied lin_win_switcher={mode} for {uname}"
"""
                    rc = self._run_subprocess(["bash", "-c", cmd], sid) or rc
                elif tid == "lin_kde_autohide":
                    hiding = "autohide" if enabled else "none"
                    cmd = f"""
QDB=$(command -v qdbus6 || command -v qdbus || true)
if [ -n "$QDB" ]; then
    sudo -H -u "{uname}" "$QDB" org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript 'var p = panels()[0]; if (p) p.hiding = "{hiding}";' 2>/dev/null || true
fi
echo "Applied lin_kde_autohide={mode} for {uname}"
"""
                    rc = self._run_subprocess(["bash", "-c", cmd], sid) or rc
                elif tid == "lin_filemgr_tree_view":
                    bval = "true" if enabled else "false"
                    vmode = "list-view" if enabled else "icon-view"
                    cmd = f"""
KWC=$(command -v kwriteconfig6 || command -v kwriteconfig5 || true)
if [ -n "$KWC" ]; then
    sudo -H -u "{uname}" mkdir -p "{home}/.config"
    sudo -H -u "{uname}" "$KWC" --file "{home}/.config/dolphinrc" --group General --key ShowFoldersPanel --type bool {bval}
    sudo -H -u "{uname}" "$KWC" --file "{home}/.config/dolphinrc" --group FoldersPanel --key LimitFoldersPanelToHome --type bool false
    sudo -H -u "{uname}" "$KWC" --file "{home}/.config/dolphinrc" --group DetailsMode --key ExpandableFolders --type bool {bval}
fi
if command -v gsettings >/dev/null 2>&1; then
    sudo -H -u "{uname}" dbus-launch gsettings set org.gnome.nautilus.list-view use-tree-view {bval} 2>/dev/null || true
    sudo -H -u "{uname}" dbus-launch gsettings set org.gnome.nautilus.preferences default-folder-viewer "'{vmode}'" 2>/dev/null || true
fi
echo "Applied lin_filemgr_tree_view={mode} for {uname}"
"""
                    rc = self._run_subprocess(["bash", "-c", cmd], sid) or rc
                elif tid == "os_dark_mode":
                    if enabled:
                        cmd = f"""
if command -v gsettings >/dev/null 2>&1; then
    sudo -H -u "{uname}" dbus-launch gsettings set org.gnome.desktop.interface color-scheme 'prefer-dark' 2>/dev/null || true
fi
if command -v plasma-apply-colorscheme >/dev/null 2>&1; then
    sudo -H -u "{uname}" plasma-apply-colorscheme BreezeDark 2>/dev/null || true
fi
echo "Applied os_dark_mode=enable for {uname}"
"""
                    else:
                        cmd = f"""
if command -v gsettings >/dev/null 2>&1; then
    sudo -H -u "{uname}" dbus-launch gsettings set org.gnome.desktop.interface color-scheme 'default' 2>/dev/null || true
fi
if command -v plasma-apply-colorscheme >/dev/null 2>&1; then
    sudo -H -u "{uname}" plasma-apply-colorscheme BreezeLight 2>/dev/null || true
fi
echo "Applied os_dark_mode=disable for {uname}"
"""
                    rc = self._run_subprocess(["bash", "-c", cmd], sid) or rc
                elif tid == "pin_terminal_dock" and enabled:
                    rc = self._execute_pin_apps_dock({"pinned_ids": [], "include_terminal": True, "users": [{"username": uname, "home": home}]}, sid) or rc
            return rc

        if stype == "mac_user_task":
            uname = spec["username"]
            task = spec["task"]
            if task == "user_dev_install":
                script = str(REPO_ROOT / "mac" / "user_dev_install.sh")
                return self._run_subprocess(
                    ["bash", "-c", 'sudo createhomedir -c -u "$CROSSOS_U" >/dev/null 2>&1 || true; sudo -H -u "$CROSSOS_U" bash "$CROSSOS_SCRIPT"'],
                    sid,
                    env={"CROSSOS_U": uname, "CROSSOS_SCRIPT": script},
                )
            return 0

        if stype == "mac_user_privacy":
            uname = spec["username"]
            home = spec.get("home") or f"/Users/{uname}"
            opts = set(spec.get("privacy_options") or [])
            admin_u = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
            lines = [
                f'sudo createhomedir -c -u "{uname}" >/dev/null 2>&1 || true',
                f'sudo mkdir -p "{home}/Library/Preferences"',
                f'sudo chown -R "{uname}:staff" "{home}/Library" 2>/dev/null || true',
            ]
            if "mac_skip_setup_assistant" in opts:
                lines.append(f"""
OS_VER="$(sw_vers -productVersion 2>/dev/null || echo "26.0")"
OS_BUILD="$(sw_vers -buildVersion 2>/dev/null || echo "25A000")"
sudo touch "{home}/.skipbuddy"
sudo chown "{uname}:staff" "{home}/.skipbuddy" 2>/dev/null || true
sudo chmod 0644 "{home}/.skipbuddy" 2>/dev/null || true
sudo python3 - "/Users/{admin_u}/Library/Preferences/com.apple.SetupAssistant.plist" "{home}/Library/Preferences/com.apple.SetupAssistant.plist" "{home}/Library/Preferences/com.apple.SetupAssistant.managed.plist" "$OS_VER" "$OS_BUILD" << 'PYEOF'
import datetime, os, plistlib, re, sys
admin_plist, user_plist, user_managed, os_ver, os_build = sys.argv[1:6]
data = {{}}
SAFE = re.compile(r"^(DidSee|LastSeen|LastPre[Ll]ogin|LastPrivacy|Skip|GestureMovieSeen|RunNonInteractive)")
if os.path.isfile(admin_plist):
    try:
        with open(admin_plist, "rb") as f:
            for k, v in plistlib.load(f).items():
                if SAFE.match(k) and isinstance(v, (bool, int, str)):
                    data[k] = v
    except Exception:
        pass
for k in [
    "DidSeeCloudSetup","DidSeeAppleAccountSetup","DidSeeAppleIDSetup","DidSeeSiriSetup","DidSeePrivacy",
    "DidSeeAppearanceSetup","DidSeeLiquidGlassSetup","DidSeeStyleSetup","DidSeeAgeGroupSetup","DidSeeAgeAssuranceSetup",
    "DidSeeTouchIDSetup","DidSeeScreenTime","DidSeeApplePaySetup","DidSeeAppStore","DidSeeActivationLock",
    "DidSeeLockdownMode","DidSeeTrueTonePrivacy","DidSeeiCloudLoginForStorageServices","DidSeeSyncSetup","DidSeeSyncSetup2",
    "DidSeeAvatarSetup","DidSeeAccessibility","DidSeeIntelligence","DidSeeUnlockWithWatch","DidSeeTermsOfAddress",
    "DidSeeSetupComplete","DidSeeWallpaperSetup","SkipCloudSetup","SkipScreenTime","SkipAccessibility","SkipAppearance",
    "SkipExpressLanguage","SkipPreferredLanguage","SkipSpokenLanguage","SkipKeyboards","SkipFirstLoginOptimization",
    "SkipExpressSettingsUpdating","RunNonInteractive","DidResetSystemServices","PostMacBuddyCleanupCompleted",
]:
    data[k] = True
data["InitialAccountOnMac"] = False
data["InitialAccountSetupDate"] = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
data["InitialSetupBuildVersion"] = os_build
data["InitialSetupProductVersion"] = os_ver
data["MiniBuddyLaunchReason"] = 0
data["MiniBuddyLaunchedPostMigration"] = False
data["MiniBuddyShouldLaunchToResumeSetup"] = False
data["GestureMovieSeen"] = "none"
data["LastPrivacyBundleVersion"] = "2"
data["LastSeenCloudProductVersion"] = os_ver
data["LastSeenDiagnosticsProductVersion"] = os_ver
data["LastSeenSiriProductVersion"] = os_ver
data["LastSeenIntelligenceProductVersion"] = os_ver
data["LastSeenAgeRangeSelectionProductVersion"] = os_ver
data["LastSeenGlassTintUpsellProductVersion"] = os_ver
data["LastSeenSyncProductVersion"] = os_ver
data["LastSeeniCloudStorageServicesProductVersion"] = os_ver
data["LastLaunchedMiniBuddyForStorageServicesVersion"] = os_ver
data["DidSeeNewFeaturesProductVersion"] = os_ver
data["LastSeenBuddyBuildVersion"] = os_build
data["LastPreLoginTasksPerformedVersion"] = os_ver
data["LastPreLoginTasksPerformedBuild"] = os_build
data["PreviousSystemVersion"] = os_ver
data["PreviousBuildVersion"] = os_build
os.makedirs(os.path.dirname(user_plist), exist_ok=True)
with open(user_plist, "wb") as f:
    plistlib.dump(data, f, fmt=plistlib.FMT_BINARY)
with open(user_managed, "wb") as f:
    plistlib.dump({{"SkipCloudSetup": True, "SkipSetupItems": ["Welcome","AppleID","AppleAccount","AgeAssurance","AgeGroup","LiquidGlass","Appearance","Analytics","Privacy","ScreenTime","Siri","Intelligence","TouchID","UpdateCompleted"]}}, f, fmt=plistlib.FMT_BINARY)
PYEOF
sudo chmod 0600 "{home}/Library/Preferences/com.apple.SetupAssistant.plist" 2>/dev/null || true
sudo chown -R "{uname}:staff" "{home}/Library/Preferences" 2>/dev/null || true
sudo -H -u "{uname}" defaults import com.apple.SetupAssistant "{home}/Library/Preferences/com.apple.SetupAssistant.plist" 2>/dev/null || true
echo "Marked macOS Setup Assistant & MiniBuddy skipped (+ .skipbuddy cookie) for {uname}"
""")
            if "mac_disable_siri" in opts:
                lines.extend([
                    f'sudo -H -u "{uname}" defaults write com.apple.assistant.support "Assistant Enabled" -bool false',
                    f'sudo -H -u "{uname}" defaults write com.apple.Siri StatusMenuVisible -bool false',
                    f'sudo -H -u "{uname}" defaults write com.apple.Siri UserHasDeclinedEnable -bool true',
                    f'sudo -H -u "{uname}" defaults write com.apple.Siri VoiceTriggerUserEnabled -bool false',
                    f'echo "Disabled Siri for {uname}"',
                ])
            if "mac_disable_analytics_ads" in opts:
                lines.extend([
                    f'sudo -H -u "{uname}" defaults write com.apple.AdLib allowApplePersonalizedAdvertising -bool false',
                    f'sudo -H -u "{uname}" defaults write com.apple.AdLib allowIdentifierForAdvertising -bool false',
                    f'sudo -H -u "{uname}" defaults write com.apple.CrashReporter DialogType -string "none"',
                    f'sudo defaults write "/Library/Application Support/CrashReporter/DiagnosticMessagesHistory.plist" AutoSubmit -bool false 2>/dev/null || true',
                    f'sudo defaults write "/Library/Application Support/CrashReporter/DiagnosticMessagesHistory.plist" ThirdPartyDataSubmit -bool false 2>/dev/null || true',
                    f'echo "Disabled Apple Personalized Ads & Diagnostics for {uname}"',
                ])
            if "mac_disable_intelligence_spotlight" in opts:
                lines.extend([
                    f'sudo -H -u "{uname}" defaults write com.apple.CloudSubscriptionFeatures.optIn auto_opt_in -bool false',
                    f'sudo -H -u "{uname}" defaults write com.apple.lookup.shared LookupSuggestionsDisabled -bool true',
                    f'sudo -H -u "{uname}" defaults write com.apple.assistant.support "Search Queries Data Sharing Status" -int 2',
                    f'echo "Disabled Apple Intelligence auto-opt-in & Spotlight suggestions for {uname}"',
                ])
            if "mac_disable_screentime" in opts:
                lines.extend([
                    f'sudo -H -u "{uname}" defaults write com.apple.SetupAssistant DidSeeScreenTime -bool true',
                    f'sudo -H -u "{uname}" defaults write com.apple.ScreenTimeAgent HasShownWelcome -bool true',
                    f'echo "Disabled Screen Time onboarding for {uname}"',
                ])
            lines.extend([
                f'sudo chown -R "{uname}:staff" "{home}/Library/Preferences" 2>/dev/null || true',
                f'sudo killall -u "{uname}" cfprefsd 2>/dev/null || true',
            ])
            return self._run_subprocess(["bash", "-c", "\n".join(lines)], sid)

        if stype == "mac_user_avatar":
            uname = spec["username"]
            apath = spec["avatar_path"]
            if not os.path.isfile(apath):
                self.log(f"Error: User picture file not found: {apath}", sid)
                return 1
            cmd = f"""
set -e
AVDIR="/Users/Shared/crossos_avatars"
sudo mkdir -p "$AVDIR"
sudo chmod 0755 "$AVDIR"
DEST="$AVDIR/{uname}.jpg"
if command -v sips >/dev/null 2>&1; then
    sudo sips -s format jpeg -Z 512 "$CROSSOS_AV" --out "$DEST" >/dev/null 2>&1 || sudo cp -f "$CROSSOS_AV" "$DEST"
else
    sudo cp -f "$CROSSOS_AV" "$DEST"
fi
sudo chmod 0644 "$DEST"
sudo dscl . -delete "/Users/{uname}" JPEGPhoto >/dev/null 2>&1 || true
sudo dscl . -delete "/Users/{uname}" Picture >/dev/null 2>&1 || true
sudo dscl . -create "/Users/{uname}" Picture "$DEST"
TMPIMP="$(mktemp /tmp/crossos_dsimport_XXXXXX)"
trap 'rm -f "$TMPIMP"' EXIT
printf '0x0A 0x5C 0x3A 0x2C dsRecTypeStandard:Users 2 dsAttrTypeStandard:RecordName externalbinary:dsAttrTypeStandard:JPEGPhoto\\n%s:%s\\n' "{uname}" "$DEST" > "$TMPIMP"
sudo /usr/bin/dsimport "$TMPIMP" /Local/Default M
echo "User picture set for {uname} (Picture + JPEGPhoto): $DEST"
"""
            return self._run_subprocess(["bash", "-c", cmd], sid, env={"CROSSOS_AV": apath})

        if stype == "mac_user_wallpaper":
            uname = spec["username"]
            home = spec["home"]
            wpath = spec["wallpaper_path"]
            if not os.path.isfile(wpath):
                self.log(f"Error: Wallpaper file not found: {wpath}", sid)
                return 1
            cmd = f"""
set -e
sudo createhomedir -c -u "{uname}" >/dev/null 2>&1 || true
PDIR="{home}/Pictures"
WP_STORE="{home}/Library/Application Support/com.apple.wallpaper/Store"
sudo mkdir -p "$PDIR" "$WP_STORE" "{home}/Library/LaunchAgents"
EXT="${{CROSSOS_WP##*.}}"
HASH="$(shasum -a 256 "$CROSSOS_WP" 2>/dev/null | awk '{{print substr($1,1,8)}}')"
[ -z "$HASH" ] && HASH="custom"
sudo rm -f "$PDIR"/crossos_wallpaper* 2>/dev/null || true
DEST="$PDIR/crossos_wallpaper_$HASH.$EXT"
sudo cp -f "$CROSSOS_WP" "$DEST"
sudo chown "{uname}:staff" "$PDIR" "$DEST" 2>/dev/null || sudo chown "{uname}" "$DEST"
sudo chmod 0644 "$DEST"

# Layer 1: Write macOS Sonoma / Sequoia / Tahoe native Wallpaper Store Index.plist directly
# (applies immediately on first login AND after WallpaperAgent reload, with zero TCC prompts)
IDX_PLIST="$WP_STORE/Index.plist"
sudo python3 - "$IDX_PLIST" "$DEST" << 'PYEOF'
import datetime, os, plistlib, sys
from pathlib import Path

idx_path, img_path = sys.argv[1:3]
img_url = Path(img_path).resolve().as_uri()
now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
cfg_bytes = plistlib.dumps({{"type": "imageFile", "url": {{"relative": img_url}}}}, fmt=plistlib.FMT_BINARY)

def make_desktop():
    return {{
        "Content": {{
            "Choices": [
                {{
                    "Configuration": cfg_bytes,
                    "Files": [],
                    "Provider": "com.apple.wallpaper.choice.image",
                }}
            ],
            "EncodedOptionValues": "$null",
            "Shuffle": "$null",
        }},
        "LastSet": now,
        "LastUse": now,
    }}

def make_idle():
    return {{
        "Content": {{
            "Choices": [
                {{
                    "Configuration": b"",
                    "Files": [],
                    "Provider": "default",
                }}
            ],
            "EncodedOptionValues": "$null",
            "Shuffle": "$null",
        }},
        "LastSet": now,
        "LastUse": now,
    }}

def update_node(node):
    if not isinstance(node, dict):
        return {{"Desktop": make_desktop(), "Idle": make_idle(), "Type": "individual"}}
    node["Type"] = "individual"
    node["Desktop"] = make_desktop()
    if "Idle" not in node:
        node["Idle"] = make_idle()
    return node

data = {{}}
if os.path.isfile(idx_path):
    try:
        with open(idx_path, "rb") as f:
            loaded = plistlib.load(f)
        if isinstance(loaded, dict):
            data = loaded
    except Exception:
        data = {{}}

data["AllSpacesAndDisplays"] = update_node(data.get("AllSpacesAndDisplays"))
data["SystemDefault"] = update_node(data.get("SystemDefault"))

displays = data.get("Displays")
if isinstance(displays, dict):
    for dk in list(displays.keys()):
        displays[dk] = update_node(displays.get(dk))
else:
    data["Displays"] = {{}}

spaces = data.get("Spaces")
if isinstance(spaces, dict):
    for sk, sv in list(spaces.items()):
        if isinstance(sv, dict):
            if "Default" in sv:
                sv["Default"] = update_node(sv.get("Default"))
            if isinstance(sv.get("Displays"), dict):
                for dk in list(sv["Displays"].keys()):
                    sv["Displays"][dk] = update_node(sv["Displays"].get(dk))
else:
    data["Spaces"] = {{}}

os.makedirs(os.path.dirname(idx_path), exist_ok=True)
with open(idx_path, "wb") as f:
    plistlib.dump(data, f, fmt=plistlib.FMT_BINARY)
PYEOF

sudo chown -R "{uname}:staff" "{home}/Library/Application Support/com.apple.wallpaper" 2>/dev/null || true
sudo chmod 0644 "$IDX_PLIST" 2>/dev/null || true

# Layer 2: If the user is currently logged into a GUI session, apply live via AppKit (JXA, zero TCC) + reload WallpaperAgent.
# Otherwise stage a one-shot zero-TCC AppKit LaunchAgent so all newly initialized displays/spaces also pick it up on first login.
CONSOLE_USER="$(stat -f %Su /dev/console 2>/dev/null || true)"
if [ "$CONSOLE_USER" = "{uname}" ] || pgrep -u "{uname}" WallpaperAgent >/dev/null 2>&1; then
    JXA_WP='function run(argv) {{ ObjC.import("AppKit"); var ws = $.NSWorkspace.sharedWorkspace; var screens = $.NSScreen.screens; var url = $.NSURL.fileURLWithPath(argv[0]); var err = Ref(); for (var i = 0; i < screens.count; i++) {{ ws.setDesktopImageURLForScreenOptionsError(url, screens.objectAtIndex(i), $.NSDictionary.dictionary, err); }} }}'
    sudo killall -u "{uname}" WallpaperAgent 2>/dev/null || true
    sleep 1
    if [ "$(id -un)" = "{uname}" ]; then
        osascript -l JavaScript -e "$JXA_WP" -- "$DEST" 2>/dev/null || true
    else
        TARGET_UID="$(id -u "{uname}" 2>/dev/null || true)"
        if [ -n "$TARGET_UID" ]; then
            sudo launchctl asuser "$TARGET_UID" sudo -H -u "{uname}" osascript -l JavaScript -e "$JXA_WP" -- "$DEST" 2>/dev/null || true
        fi
    fi
    sudo rm -f "{home}/Library/LaunchAgents/com.crossos.setwallpaper.plist" "{home}/Library/Application Support/crossos_apply_wallpaper.sh" 2>/dev/null || true
    echo "Wallpaper saved and applied immediately via Wallpaper Store + AppKit for {uname}: $DEST"
else
    HELPER="{home}/Library/Application Support/crossos_apply_wallpaper.sh"
    sudo mkdir -p "{home}/Library/Application Support"
    sudo tee "$HELPER" >/dev/null << 'WPEOF'
#!/bin/bash
IMG="$1"
[ -f "$IMG" ] || exit 0
for _ in 1 2 3 4 5 6; do
    if osascript -l JavaScript - "$IMG" << 'JXAEOF' 2>/dev/null
function run(argv) {{
  ObjC.import("AppKit");
  var screens = $.NSScreen.screens;
  if (!screens || screens.count === 0) {{ $.exit(2); }}
  var ws = $.NSWorkspace.sharedWorkspace;
  var url = $.NSURL.fileURLWithPath(argv[0]);
  var err = Ref();
  var allOk = true;
  for (var i = 0; i < screens.count; i++) {{
    var ok = ws.setDesktopImageURLForScreenOptionsError(url, screens.objectAtIndex(i), $.NSDictionary.dictionary, err);
    if (!ok) allOk = false;
  }}
  if (!allOk) {{ $.exit(1); }}
}}
JXAEOF
    then
        rm -f "$HOME/Library/LaunchAgents/com.crossos.setwallpaper.plist" "$0"
        exit 0
    fi
    sleep 2
done
rm -f "$HOME/Library/LaunchAgents/com.crossos.setwallpaper.plist" "$0"
WPEOF
    sudo chmod 0755 "$HELPER"
    PLIST="{home}/Library/LaunchAgents/com.crossos.setwallpaper.plist"
    sudo tee "$PLIST" >/dev/null << PLEOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.crossos.setwallpaper</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$HELPER</string><string>$DEST</string></array>
  <key>RunAtLoad</key><true/>
</dict></plist>
PLEOF
    sudo chown -R "{uname}:staff" "{home}/Library/Application Support" "{home}/Library/LaunchAgents" 2>/dev/null || true
    echo "Wallpaper written to Wallpaper Store Index.plist + staged via zero-TCC AppKit LaunchAgent for {uname}'s next login: $DEST"
fi
"""
            return self._run_subprocess(["bash", "-c", cmd], sid, env={"CROSSOS_WP": wpath})

        if stype == "mac_user_overrides":
            uname = spec["username"]
            home = spec.get("home") or f"/Users/{uname}"
            overrides = spec.get("overrides") or {}
            rc = 0
            # Ensure user home & Preferences exist before applying per-user defaults
            self._run_subprocess(
                ["bash", "-c", f'sudo createhomedir -c -u "{uname}" >/dev/null 2>&1 || true; sudo mkdir -p "{home}/Library/Preferences"; sudo chown -R "{uname}:staff" "{home}/Library" 2>/dev/null || true'],
                sid,
            )
            for tid, mode in overrides.items():
                enabled = (mode == "enable")
                if tid == "mac_scroll_windows":
                    val = "false" if enabled else "true"
                    rc = self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "write", "NSGlobalDomain", "com.apple.swipescrolldirection", "-bool", val], sid) or rc
                elif tid == "mac_autohide_menubar":
                    hide_v = "true" if enabled else "false"
                    fs_v = "false" if enabled else "true"
                    rc = self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "write", "NSGlobalDomain", "_HIHideMenuBar", "-bool", hide_v], sid) or rc
                    rc = self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "write", "NSGlobalDomain", "AppleMenuBarVisibleInFullscreen", "-bool", fs_v], sid) or rc
                elif tid == "mac_finder_tree_view":
                    bval = "true" if enabled else "false"
                    view = "Nlsv" if enabled else "icnv"
                    rc = self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "write", "com.apple.finder", "FXPreferredViewStyle", "-string", view], sid) or rc
                    rc = self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "write", "com.apple.finder", "_FXSortFoldersFirst", "-bool", bval], sid) or rc
                    rc = self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "write", "com.apple.finder", "ShowPathbar", "-bool", bval], sid) or rc
                    rc = self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "write", "com.apple.finder", "ShowStatusBar", "-bool", bval], sid) or rc
                    rc = self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "write", "com.apple.finder", "ShowSidebar", "-bool", bval], sid) or rc
                    rc = self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "write", "NSGlobalDomain", "AppleShowAllExtensions", "-bool", bval], sid) or rc
                elif tid == "os_dark_mode":
                    if enabled:
                        rc = self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "write", "NSGlobalDomain", "AppleInterfaceStyle", "-string", "Dark"], sid) or rc
                    else:
                        self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "delete", "NSGlobalDomain", "AppleInterfaceStyle"], sid)
                elif tid == "mac_fast_keyboard":
                    if enabled:
                        rc = self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "write", "NSGlobalDomain", "KeyRepeat", "-int", "2"], sid) or rc
                        rc = self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "write", "NSGlobalDomain", "InitialKeyRepeat", "-int", "15"], sid) or rc
                        rc = self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "write", "NSGlobalDomain", "ApplePressAndHoldEnabled", "-bool", "false"], sid) or rc
                        rc = self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "write", "NSGlobalDomain", "NSAutomaticQuoteSubstitutionEnabled", "-bool", "false"], sid) or rc
                        rc = self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "write", "NSGlobalDomain", "NSAutomaticDashSubstitutionEnabled", "-bool", "false"], sid) or rc
                    else:
                        rc = self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "write", "NSGlobalDomain", "KeyRepeat", "-int", "6"], sid) or rc
                        rc = self._run_subprocess(["sudo", "-H", "-u", uname, "defaults", "write", "NSGlobalDomain", "ApplePressAndHoldEnabled", "-bool", "true"], sid) or rc
                elif tid == "pin_terminal_dock" and enabled:
                    rc = self._execute_pin_apps_dock({"pinned_ids": [], "include_terminal": True, "users": [{"username": uname, "home": home}]}, sid) or rc
            self._run_subprocess(["bash", "-c", f'sudo killall -u "{uname}" cfprefsd 2>/dev/null || true'], sid)
            return rc

        if stype == "win_user_tasks":
            return self._execute_win_user_tasks(spec, sid)

        self.log(f"Unknown execution type: {stype}", sid)
        return 1

    def _execute_pin_apps_dock(self, spec: dict, sid: str) -> int:
        """Configure Dock (macOS) or Taskbar (Windows/Linux): remove unwanted items and pin selected apps (+ Terminal)."""
        pinned_ids = spec.get("pinned_ids") or []
        include_terminal = bool(spec.get("include_terminal", False))
        remove_items = [str(x).strip() for x in (spec.get("remove_items") or []) if str(x).strip()]
        add_paths = [str(x).strip() for x in (spec.get("add_paths") or []) if str(x).strip()]
        replace_defaults = bool(spec.get("replace_defaults", False))
        target_users = spec.get("users") or []

        if OS_KEY == "macos":
            apps: list[str] = []
            if include_terminal:
                apps.append("/System/Applications/Utilities/Terminal.app")
            for pid in pinned_ids:
                app_p = (APP_PIN_TARGETS.get(pid) or {}).get("mac_app")
                if app_p and app_p not in apps:
                    apps.append(app_p)
            for extra_p in add_paths:
                if extra_p and extra_p not in apps:
                    apps.append(extra_p)
            if not apps and not remove_items:
                return 0
            user_specs = [
                {"username": u["username"], "home": u.get("home") or f"/Users/{u['username']}"}
                for u in target_users
                if u.get("username")
            ]
            if not user_specs:
                curr_u = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
                if curr_u:
                    user_specs = [{"username": curr_u, "home": f"/Users/{curr_u}"}]
            py_dock = r"""
import json, os, plistlib, shutil, subprocess, sys, tempfile, urllib.parse
from pathlib import Path

add_apps = json.loads(os.environ["CROSSOS_PIN_APPS"])
rem_raw = json.loads(os.environ["CROSSOS_REM_APPS"])
users = json.loads(os.environ["CROSSOS_PIN_USERS"])
curr = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
default_dock_path = Path("/System/Library/CoreServices/Dock.app/Contents/Resources/default.plist")

def norm_path(raw: str) -> str:
    s = (raw or "").strip()
    if s.startswith("file://"):
        s = urllib.parse.unquote(urllib.parse.urlparse(s).path)
    return s.rstrip("/")

def norm_keys(raw: str) -> set[str]:
    p = norm_path(raw)
    base = os.path.basename(p).lower()
    stem = base[:-4] if base.endswith(".app") else base
    out = set()
    if p:
        out.add(p.lower())
    if base:
        out.add(base)
    if stem:
        out.add(stem)
    return out

rem_keys = set()
for r in rem_raw:
    rem_keys |= norm_keys(r)

def tile_keys(entry: dict) -> set[str]:
    td = entry.get("tile-data") if isinstance(entry, dict) else None
    if not isinstance(td, dict):
        return set()
    fd = td.get("file-data") or {}
    keys = norm_keys(fd.get("_CFURLString") or "")
    lbl = (td.get("file-label") or "").strip().lower()
    if lbl:
        keys.add(lbl)
        keys.add(lbl + ".app")
    return keys

for uinfo in users:
    uname = uinfo["username"]
    home = uinfo.get("home") or f"/Users/{uname}"
    is_curr = (uname == curr and os.geteuid() != 0)
    plist_path = Path(home) / "Library" / "Preferences" / "com.apple.dock.plist"

    if not is_curr:
        subprocess.run(["sudo", "createhomedir", "-c", "-u", uname], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["sudo", "mkdir", "-p", str(plist_path.parent)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    dock_data = None
    seeded = False
    # Read existing Dock plist (via sudo cat for other users since Library/Preferences is 0700)
    if is_curr:
        if plist_path.is_file():
            try:
                dock_data = plistlib.loads(plist_path.read_bytes())
            except Exception:
                dock_data = None
    else:
        p_read = subprocess.run(["sudo", "cat", str(plist_path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if p_read.returncode == 0 and p_read.stdout:
            try:
                dock_data = plistlib.loads(p_read.stdout)
            except Exception:
                dock_data = None

    if not isinstance(dock_data, dict) or "persistent-apps" not in dock_data:
        # New user (never logged in yet): seed from macOS default.plist so Downloads & version are preserved
        if default_dock_path.is_file():
            try:
                dock_data = plistlib.loads(default_dock_path.read_bytes())
                seeded = True
            except Exception:
                dock_data = {"version": 1, "persistent-apps": [], "persistent-others": []}
        else:
            dock_data = {"version": 1, "persistent-apps": [], "persistent-others": []}
            seeded = True

    cur_apps = list(dock_data.get("persistent-apps") or [])
    new_apps = []
    removed_names = []
    for entry in cur_apps:
        tk = tile_keys(entry)
        if rem_keys and (tk & rem_keys):
            td = entry.get("tile-data") or {}
            nm = (td.get("file-label") or "").strip() or os.path.basename(norm_path((td.get("file-data") or {}).get("_CFURLString") or ""))
            removed_names.append(nm or "item")
            continue
        new_apps.append(entry)

    existing_keys = set()
    for entry in new_apps:
        existing_keys |= tile_keys(entry)

    added_names = []
    for app_path in add_apps:
        if not os.path.exists(app_path):
            print(f"Skipping missing app bundle for {uname}: {app_path}")
            continue
        ak = norm_keys(app_path)
        if ak & existing_keys:
            print(f"Already in Dock for {uname}: {os.path.basename(app_path)}")
            continue
        new_apps.append({
            "tile-data": {
                "file-data": {
                    "_CFURLString": app_path,
                    "_CFURLStringType": 0,
                }
            },
            "tile-type": "file-tile",
        })
        existing_keys |= ak
        added_names.append(os.path.basename(app_path))

    changed = bool(removed_names or added_names or seeded)
    if not changed:
        print(f"Dock already matches configuration for {uname}.")
        continue

    dock_data["persistent-apps"] = new_apps
    if "version" not in dock_data:
        dock_data["version"] = 1

    with tempfile.NamedTemporaryFile(prefix="crossos_dock_", suffix=".plist", delete=False) as tf:
        tmp_path = tf.name
        plistlib.dump(dock_data, tf, fmt=plistlib.FMT_BINARY)
    os.chmod(tmp_path, 0o644)
    try:
        if is_curr:
            r = subprocess.run(["defaults", "import", "com.apple.dock", tmp_path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if r.returncode != 0:
                shutil.copy2(tmp_path, plist_path)
            subprocess.run(["killall", "cfprefsd"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["killall", "Dock"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            r = subprocess.run(["sudo", "-H", "-u", uname, "defaults", "import", "com.apple.dock", tmp_path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if r.returncode != 0:
                subprocess.run(["sudo", "cp", "-f", tmp_path, str(plist_path)], check=False)
            subprocess.run(["sudo", "chown", f"{uname}:staff", str(plist_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["sudo", "chmod", "0600", str(plist_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["sudo", "killall", "-u", uname, "cfprefsd"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if subprocess.run(["pgrep", "-u", uname, "Dock"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                subprocess.run(["sudo", "killall", "-u", uname, "Dock"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        summary = []
        if removed_names:
            summary.append(f"removed {len(removed_names)} ({', '.join(removed_names)})")
        if added_names:
            summary.append(f"pinned {len(added_names)} ({', '.join(added_names)})")
        if seeded and not summary:
            summary.append("seeded default Dock")
        print(f"Updated Dock for {uname}: {'; '.join(summary)}")
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
"""
            return self._run_subprocess(
                [sys.executable, "-c", py_dock],
                sid,
                env={
                    "CROSSOS_PIN_APPS": json.dumps(apps),
                    "CROSSOS_REM_APPS": json.dumps(remove_items),
                    "CROSSOS_PIN_USERS": json.dumps(user_specs),
                },
            )

        if OS_KEY == "linux":
            desktop_candidates: list[list[str]] = []
            if include_terminal:
                desktop_candidates.append(["org.kde.konsole.desktop", "org.gnome.Terminal.desktop", "org.gnome.Console.desktop"])
            for pid in pinned_ids:
                cands = (APP_PIN_TARGETS.get(pid) or {}).get("desktop") or []
                if cands:
                    desktop_candidates.append(cands)
            resolved: list[str] = []
            search_dirs = [Path("/usr/share/applications"), Path("/usr/local/share/applications")]
            for cands in desktop_candidates:
                picked = None
                for c in cands:
                    if any((d / c).exists() for d in search_dirs):
                        picked = c
                        break
                resolved.append(picked or cands[0])
            if not resolved and not remove_items:
                return 0
            usernames = [u["username"] for u in target_users if u.get("username")]
            cmd = r"""
import json, os, re, shutil, subprocess
from pathlib import Path
ids = json.loads(os.environ["CROSSOS_PIN_DESKTOP"])
rem_ids = set(json.loads(os.environ["CROSSOS_REM_DESKTOP"]))
users = json.loads(os.environ["CROSSOS_PIN_USERS"])
# 1. GNOME favorite-apps
if shutil.which("gsettings") or Path("/usr/share/gnome-shell").exists():
    for u in users:
        p = subprocess.run(["sudo", "-H", "-u", u, "dbus-launch", "gsettings", "get", "org.gnome.shell", "favorite-apps"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        cur = re.findall(r"'([^']+)'", p.stdout) if p.returncode == 0 else []
        merged = [x for x in cur if x not in rem_ids]
        for did in ids:
            if did not in merged:
                merged.append(did)
        arr = "[" + ", ".join(f"'{x}'" for x in merged) + "]"
        subprocess.run(["sudo", "-H", "-u", u, "dbus-launch", "gsettings", "set", "org.gnome.shell", "favorite-apps", arr], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f"Updated GNOME dock favorites for {u}: removed {len(rem_ids)}, pinned {len(ids)}")
# 2. KDE Plasma Task Manager launchers
qdbus = shutil.which("qdbus6") or shutil.which("qdbus")
if qdbus:
    add_list = json.dumps([f"applications:{x}" for x in ids])
    rem_list = json.dumps([f"applications:{x}" for x in rem_ids])
    js = f'''
var toAdd = {add_list};
var toRem = {rem_list};
panels().forEach(function(p) {{
  p.widgets().forEach(function(w) {{
    if (w.type.indexOf("taskmanager") !== -1) {{
      w.currentConfigGroup = ["General"];
      var cur = String(w.readConfig("launchers", "")).split(",").filter(function(s){{return s.length>0 && toRem.indexOf(s) === -1;}});
      toAdd.forEach(function(item){{ if (cur.indexOf(item) === -1) cur.push(item); }});
      w.writeConfig("launchers", cur.join(","));
    }}
  }});
}});
'''
    curr = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
    if curr and curr != "root":
        subprocess.run(["sudo", "-H", "-u", curr, qdbus, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", js], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f"Updated KDE Plasma taskbar launchers for {curr}: removed {len(rem_ids)}, pinned {len(ids)}")
"""
            return self._run_subprocess(
                [sys.executable, "-c", cmd],
                sid,
                env={
                    "CROSSOS_PIN_DESKTOP": json.dumps(resolved),
                    "CROSSOS_REM_DESKTOP": json.dumps(remove_items),
                    "CROSSOS_PIN_USERS": json.dumps(usernames),
                },
            )

        if OS_KEY == "windows":
            # Build clean, comment-free UTF-8 LayoutModification.xml for C:\Users\Default\AppData\Local\Microsoft\Windows\Shell
            pin_nodes: list[str] = []
            if include_terminal:
                pin_nodes.append('        <taskbar:UWA AppUserModelID="Microsoft.WindowsTerminal_8wekyb3d8bbwe!App"/>')
                cmd_lnk = r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\System Tools\Command Prompt.lnk"
                pin_nodes.append(f'        <taskbar:DesktopApp DesktopApplicationLinkPath="{cmd_lnk}"/>')
            for pid in pinned_ids:
                cands = (APP_PIN_TARGETS.get(pid) or {}).get("win_lnk") or []
                chosen = next((c for c in cands if os.path.exists(c)), cands[0] if cands else "")
                if chosen:
                    pin_nodes.append(f'        <taskbar:DesktopApp DesktopApplicationLinkPath="{chosen}"/>')
            if not pin_nodes and not replace_defaults:
                return 0
            layout_attr = ' PinListPlacement="Replace"' if (replace_defaults or remove_items) else ""
            xml_content = (
                '<?xml version="1.0" encoding="utf-8"?>\r\n'
                '<LayoutModificationTemplate\r\n'
                '    xmlns="http://schemas.microsoft.com/Start/2014/LayoutModification"\r\n'
                '    xmlns:defaultlayout="http://schemas.microsoft.com/Start/2014/FullDefaultLayout"\r\n'
                '    xmlns:start="http://schemas.microsoft.com/Start/2014/StartLayout"\r\n'
                '    xmlns:taskbar="http://schemas.microsoft.com/Start/2014/TaskbarLayout"\r\n'
                '    Version="1">\r\n'
                '  <CustomTaskbarLayoutCollection>\r\n'
                f'    <defaultlayout:TaskbarLayout{layout_attr}>\r\n'
                '      <taskbar:TaskbarPinList>\r\n'
                + ("\r\n".join(pin_nodes) + "\r\n" if pin_nodes else "")
                + '      </taskbar:TaskbarPinList>\r\n'
                '    </defaultlayout:TaskbarLayout>\r\n'
                '  </CustomTaskbarLayoutCollection>\r\n'
                '</LayoutModificationTemplate>\r\n'
            )
            shell_dir = Path(r"C:\Users\Default\AppData\Local\Microsoft\Windows\Shell")
            shell_dir.mkdir(parents=True, exist_ok=True)
            xml_path = shell_dir / "LayoutModification.xml"
            xml_path.write_text(xml_content, encoding="utf-8")
            self.log(f"Wrote Windows 11 Default User taskbar pin layout ({len(pin_nodes)} pin(s), replace={bool(layout_attr)}) to {xml_path}", sid)
            return 0
        return 0

    def _execute_shared_writable_dir(self, spec: dict, sid: str) -> int:
        """Apply inheritable all-user write permissions and sanitize existing contents/Git repos for a folder."""
        ok_dir, norm_or_err = validate_shared_writable_dir(spec.get("directory") or "")
        if not ok_dir:
            self.log(f"Error: {norm_or_err}", sid)
            return 1
        target_dir = norm_or_err
        if OS_KEY == "macos":
            script = str(REPO_ROOT / "mac" / "settings" / "admin_share_folder.sh")
            return self._run_subprocess(["bash", script, target_dir], sid)
        if OS_KEY == "linux":
            script = str(REPO_ROOT / "lin" / "settings" / "admin_share_folder.sh")
            return self._run_subprocess(["bash", script, target_dir], sid)
        script = str(REPO_ROOT / "win" / "installers" / "admin_share_folder.bat")
        return self._run_subprocess(["cmd", "/c", script, target_dir], sid)

    def _execute_terminal_default_dir(self, spec: dict, sid: str) -> int:
        """Configure default interactive Terminal / CMD starting directory safely (never breaks non-interactive scripts)."""
        target_dir = (spec.get("directory") or "").strip()
        target_users = spec.get("users") or []
        if not target_dir:
            return 0

        if OS_KEY == "windows":
            ps = r"""
$dir = $env:CROSSOS_TERM_DIR
if (-not (Test-Path $dir)) {
    New-Item -ItemType Directory -Path $dir -Force | Out-Null
    icacls $dir /grant "*S-1-5-32-545:(OI)(CI)(M)" 2>$null | Out-Null
}
Write-Host ("Ensured terminal default folder exists: " + $dir)

# 1. Update Windows Terminal settings.json for current user and existing local profiles
$profiles = @($env:USERPROFILE)
Get-CimInstance Win32_UserProfile | Where-Object { -not $_.Special -and $_.LocalPath } | ForEach-Object { $profiles += $_.LocalPath }
$profiles = $profiles | Select-Object -Unique

foreach ($prof in $profiles) {
    $wtPaths = @(
        (Join-Path $prof "AppData\Local\Packages\Microsoft.WindowsTerminal_8wekyb3d8bbwe\LocalState\settings.json"),
        (Join-Path $prof "AppData\Local\Microsoft\Windows Terminal\settings.json")
    )
    foreach ($wt in $wtPaths) {
        if (Test-Path $wt) {
            try {
                $json = Get-Content $wt -Raw | ConvertFrom-Json
                if (-not $json.profiles) { $json | Add-Member -NotePropertyName profiles -NotePropertyValue ([PSCustomObject]@{}) -Force }
                if (-not $json.profiles.defaults) { $json.profiles | Add-Member -NotePropertyName defaults -NotePropertyValue ([PSCustomObject]@{}) -Force }
                $json.profiles.defaults | Add-Member -NotePropertyName startingDirectory -NotePropertyValue $dir -Force
                $json | ConvertTo-Json -Depth 12 | Set-Content -Path $wt -Encoding UTF8
                Write-Host ("Updated Windows Terminal startingDirectory in: " + $wt)
            } catch {
                Write-Host ("Warning: Could not update " + $wt + ": " + $_)
            }
        }
    }
    # 2. Update Command Prompt.lnk WorkingDirectory (safe: never breaks batch scripts via Command Processor AutoRun)
    $cmdLnk = Join-Path $prof "AppData\Roaming\Microsoft\Windows\Start Menu\Programs\System Tools\Command Prompt.lnk"
    if (Test-Path $cmdLnk) {
        try {
            $ws = New-Object -ComObject WScript.Shell
            $sc = $ws.CreateShortcut($cmdLnk)
            $sc.WorkingDirectory = $dir
            $sc.Save()
            Write-Host ("Updated Command Prompt shortcut WorkingDirectory: " + $cmdLnk)
        } catch {}
    }
    # 3. Interactive PowerShell profile starting directory (only redirects from $HOME or System32)
    foreach ($psRel in @("Documents\WindowsPowerShell\Microsoft.PowerShell_profile.ps1", "Documents\PowerShell\Microsoft.PowerShell_profile.ps1")) {
        $pf = Join-Path $prof $psRel
        $pdir = Split-Path $pf -Parent
        if (Test-Path (Split-Path $pdir -Parent)) {
            if (-not (Test-Path $pdir)) { New-Item -ItemType Directory -Path $pdir -Force | Out-Null }
            $marker = "# CrossOS default terminal folder"
            $line = "$marker`r`nif (`$Host.Name -eq 'ConsoleHost' -and (`$PWD.Path -eq `$HOME -or `$PWD.Path -ieq 'C:\Windows\System32') -and (Test-Path '$dir')) { Set-Location '$dir' }"
            $existing = if (Test-Path $pf) { Get-Content $pf -Raw } else { "" }
            if ($existing -notmatch [regex]::Escape($marker)) {
                Add-Content -Path $pf -Value ("`r`n" + $line + "`r`n") -Encoding UTF8
            }
        }
    }
}
Write-Host "Default Terminal / CMD folder configuration complete."
"""
            return self._run_subprocess(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                sid,
                env={"CROSSOS_TERM_DIR": target_dir},
            )

        # Linux & macOS
        usernames = [{"username": u["username"], "home": u.get("home", "")} for u in target_users if u.get("username")]
        py_shell = r"""
import json, os, re, shutil, subprocess
from pathlib import Path

raw_dir = os.environ["CROSSOS_TERM_DIR"].strip()
users = json.loads(os.environ["CROSSOS_TERM_USERS"])
os_key = os.environ["CROSSOS_OS_KEY"]

BEGIN = "# >>> CrossOS default terminal folder >>>"
END = "# <<< CrossOS default terminal folder <<<"

def update_rc(rc_path: Path, block: str, uname: str | None = None):
    rc_path.parent.mkdir(parents=True, exist_ok=True)
    text = rc_path.read_text(encoding="utf-8", errors="replace") if rc_path.exists() else ""
    pattern = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END), re.S)
    if pattern.search(text):
        new_text = pattern.sub(block, text)
    else:
        sep = "\n" if text and not text.endswith("\n") else ""
        new_text = text + sep + "\n" + block + "\n"
    rc_path.write_text(new_text, encoding="utf-8")
    if uname:
        subprocess.run(["chown", uname, str(rc_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

if os_key == "linux":
    # Update /etc/skel/.bashrc for future users
    skel_block = f'{BEGIN}\n[[ $- == *i* ]] && [ "$PWD" = "$HOME" ] && {{ _d="{raw_dir}"; _d="${{_d/#\\~/$HOME}}"; [ -d "$_d" ] && cd "$_d"; }}\n{END}'
    if Path("/etc/skel").is_dir():
        update_rc(Path("/etc/skel/.bashrc"), skel_block)
    for u in users:
        uname, home = u["username"], u.get("home") or f"/home/{u['username']}"
        resolved = raw_dir.replace("~", home, 1) if raw_dir.startswith("~") else raw_dir
        Path(resolved).mkdir(parents=True, exist_ok=True)
        if resolved.startswith(home):
            subprocess.run(["chown", "-R", f"{uname}:{uname}", resolved], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.run(["chmod", "0777", resolved], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        block = f'{BEGIN}\n[[ $- == *i* ]] && [ "$PWD" = "$HOME" ] && [ -d "{resolved}" ] && cd "{resolved}"\n{END}'
        update_rc(Path(home) / ".bashrc", block, uname)
        if (Path(home) / ".zshrc").exists():
            update_rc(Path(home) / ".zshrc", block, uname)
        print(f"Configured default terminal folder for {uname} -> {resolved}")
else:
    # macOS (zsh default shell)
    for u in users:
        uname, home = u["username"], u.get("home") or f"/Users/{u['username']}"
        resolved = raw_dir.replace("~", home, 1) if raw_dir.startswith("~") else raw_dir
        subprocess.run(["sudo", "-A", "mkdir", "-p", resolved], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if resolved.startswith(home):
            subprocess.run(["sudo", "-A", "chown", f"{uname}:staff", resolved], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        block = f'{BEGIN}\n[[ -o interactive ]] && [[ "$PWD" == "$HOME" ]] && [ -d "{resolved}" ] && cd "{resolved}"\n{END}'
        rc = Path(home) / ".zshrc"
        cur = ""
        if rc.exists():
            cur = rc.read_text(encoding="utf-8", errors="replace")
        pattern = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END), re.S)
        new_text = pattern.sub(block, cur) if pattern.search(cur) else (cur + ("\n" if cur and not cur.endswith("\n") else "") + "\n" + block + "\n")
        subprocess.run(["sudo", "-A", "tee", str(rc)], input=new_text, text=True, stdout=subprocess.DEVNULL)
        subprocess.run(["sudo", "-A", "chown", f"{uname}:staff", str(rc)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f"Configured default macOS Terminal folder for {uname} -> {resolved}")
"""
        return self._run_subprocess(
            [sys.executable, "-c", py_shell],
            sid,
            env={"CROSSOS_TERM_DIR": target_dir, "CROSSOS_TERM_USERS": json.dumps(usernames), "CROSSOS_OS_KEY": OS_KEY},
        )

    def _win_tweak_reg_commands(self, root_key: str, tweaks: dict) -> list[str]:
        """Generate Windows registry commands for Explorer & OS tweaks against a given hive root (e.g. HKCU or HKU\\TempHive)."""
        cmds: list[str] = []
        adv = f"{root_key}\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\Advanced"
        sizer = f"{root_key}\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\Modules\\GlobalSettings\\Sizer"

        if "win_explorer_nav_pane" in tweaks:
            on = bool(tweaks["win_explorer_nav_pane"])
            cmds.append(f'reg add "{adv}" /v "NavPaneShowAllFolders" /t REG_DWORD /d {1 if on else 0} /f >nul')
            # PageSpaceControlSizer byte 4 controls Navigation Pane visible (01) vs hidden (00)
            hex_val = "300100000100000000000000DE060000" if on else "300100000000000000000000DE060000"
            cmds.append(f'reg add "{sizer}" /v "PageSpaceControlSizer" /t REG_BINARY /d {hex_val} /f >nul')
        if "win_explorer_expand_folder" in tweaks:
            on = bool(tweaks["win_explorer_expand_folder"])
            cmds.append(f'reg add "{adv}" /v "NavPaneExpandToCurrentFolder" /t REG_DWORD /d {1 if on else 0} /f >nul')
        if "win_show_file_ext" in tweaks:
            on = bool(tweaks["win_show_file_ext"])
            cmds.append(f'reg add "{adv}" /v "HideFileExt" /t REG_DWORD /d {0 if on else 1} /f >nul')
        if "win_show_hidden_files" in tweaks:
            on = bool(tweaks["win_show_hidden_files"])
            cmds.append(f'reg add "{adv}" /v "Hidden" /t REG_DWORD /d {1 if on else 2} /f >nul')
        if "os_dark_mode" in tweaks:
            on = bool(tweaks["os_dark_mode"])
            pers = f"{root_key}\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize"
            val = 0 if on else 1
            cmds.append(f'reg add "{pers}" /v "AppsUseLightTheme" /t REG_DWORD /d {val} /f >nul')
            cmds.append(f'reg add "{pers}" /v "SystemUsesLightTheme" /t REG_DWORD /d {val} /f >nul')
        if "win_classic_context_menu" in tweaks:
            on = bool(tweaks["win_classic_context_menu"])
            clsid = f"{root_key}\\Software\\Classes\\CLSID\\{{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}}"
            cdm = f"{root_key}\\Software\\Microsoft\\Windows\\CurrentVersion\\ContentDeliveryManager"
            if on:
                cmds.append(f'reg add "{clsid}\\InprocServer32" /ve /t REG_SZ /d "" /f >nul')
                cmds.append(f'reg add "{cdm}" /v "SubscribedContent-338389Enabled" /t REG_DWORD /d 0 /f >nul')
                cmds.append(f'reg add "{adv}" /v "Start_IrisRecommendations" /t REG_DWORD /d 0 /f >nul')
            else:
                cmds.append(f'reg delete "{clsid}" /f >nul 2>&1')
        return cmds

    def _execute_default_browser_firefox(self, spec: dict, sid: str) -> int:
        if OS_KEY == "windows":
            ff = r"C:\Program Files\Mozilla Firefox\firefox.exe"
            if not os.path.exists(ff):
                self.log("Firefox not found at C:\\Program Files\\Mozilla Firefox\\firefox.exe; skipping default browser setup.", sid)
                return 0
            return self._run_subprocess([ff, "-setDefaultBrowser"], sid)
        if OS_KEY == "linux":
            cmd = """
if [ -x /usr/bin/firefox ]; then
    update-alternatives --set x-www-browser /usr/bin/firefox 2>/dev/null || true
    while IFS=: read -r uname _ uid _ _ _ _; do
        if [ "$uid" -ge 1000 ] && [ "$uname" != "nobody" ]; then
            sudo -H -u "$uname" xdg-settings set default-web-browser firefox.desktop 2>/dev/null || true
        fi
    done < /etc/passwd
    echo "Set Firefox as default browser."
else
    echo "Firefox not found; skipping."
fi
"""
            return self._run_subprocess(["bash", "-c", cmd], sid)
        # macOS
        if os.path.isdir("/Applications/Firefox.app"):
            self.log("Requesting Firefox default browser registration (macOS may show a confirmation prompt on first launch).", sid)
            return self._run_subprocess(["open", "-a", "Firefox", "--args", "--make-default-browser"], sid)
        self.log("Firefox.app not found; skipping default browser setup.", sid)
        return 0

    def _execute_system_tweaks(self, tweaks: dict, sid: str) -> int:
        if OS_KEY == "windows":
            # Apply to current user HKCU, Default User NTUSER.DAT (future users), and all existing local user profiles
            reg_json = json.dumps(tweaks)
            ps = r"""
$tweaks = $env:CROSSOS_TWEAKS | ConvertFrom-Json
function Apply-TweaksToRoot([string]$root) {
    $adv = "$root\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
    $sizer = "$root\Software\Microsoft\Windows\CurrentVersion\Explorer\Modules\GlobalSettings\Sizer"
    if ($null -ne $tweaks.win_explorer_nav_pane) {
        $on = [bool]$tweaks.win_explorer_nav_pane
        reg add $adv /v "NavPaneShowAllFolders" /t REG_DWORD /d $(if ($on) { 1 } else { 0 }) /f | Out-Null
        $hex = if ($on) { "300100000100000000000000DE060000" } else { "300100000000000000000000DE060000" }
        reg add $sizer /v "PageSpaceControlSizer" /t REG_BINARY /d $hex /f | Out-Null
    }
    if ($null -ne $tweaks.win_explorer_expand_folder) {
        $on = [bool]$tweaks.win_explorer_expand_folder
        reg add $adv /v "NavPaneExpandToCurrentFolder" /t REG_DWORD /d $(if ($on) { 1 } else { 0 }) /f | Out-Null
    }
    if ($null -ne $tweaks.win_show_file_ext) {
        $on = [bool]$tweaks.win_show_file_ext
        reg add $adv /v "HideFileExt" /t REG_DWORD /d $(if ($on) { 0 } else { 1 }) /f | Out-Null
    }
    if ($null -ne $tweaks.win_show_hidden_files) {
        $on = [bool]$tweaks.win_show_hidden_files
        reg add $adv /v "Hidden" /t REG_DWORD /d $(if ($on) { 1 } else { 2 }) /f | Out-Null
    }
    if ($null -ne $tweaks.os_dark_mode) {
        $v = if ([bool]$tweaks.os_dark_mode) { 0 } else { 1 }
        $pers = "$root\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        reg add $pers /v "AppsUseLightTheme" /t REG_DWORD /d $v /f | Out-Null
        reg add $pers /v "SystemUsesLightTheme" /t REG_DWORD /d $v /f | Out-Null
    }
    if ($null -ne $tweaks.win_classic_context_menu) {
        $clsid = "$root\Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}"
        $cdm = "$root\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
        if ([bool]$tweaks.win_classic_context_menu) {
            reg add "$clsid\InprocServer32" /ve /t REG_SZ /d "" /f | Out-Null
            reg add $cdm /v "SubscribedContent-338389Enabled" /t REG_DWORD /d 0 /f | Out-Null
            reg add $adv /v "Start_IrisRecommendations" /t REG_DWORD /d 0 /f | Out-Null
        } else {
            reg delete $clsid /f 2>$null | Out-Null
        }
    }
}

Write-Host "Applying Windows OS tweaks to current user..."
Apply-TweaksToRoot "HKCU"

Write-Host "Applying Windows OS tweaks to Default User profile (all future accounts)..."
reg load HKU\CrossOSDefaultUser "C:\Users\Default\NTUSER.DAT" 2>$null
if ($LASTEXITCODE -eq 0) {
    Apply-TweaksToRoot "HKU\CrossOSDefaultUser"
    reg unload HKU\CrossOSDefaultUser 2>$null | Out-Null
}

Get-CimInstance Win32_UserProfile | Where-Object { -not $_.Special -and $_.LocalPath -and (Test-Path (Join-Path $_.LocalPath "NTUSER.DAT")) } | ForEach-Object {
    $sid = $_.SID
    $dat = Join-Path $_.LocalPath "NTUSER.DAT"
    if (Test-Path ("Registry::HKEY_USERS\" + $sid)) {
        Write-Host ("Applying tweaks to active user hive: " + $_.LocalPath)
        Apply-TweaksToRoot ("HKU\" + $sid)
    } else {
        reg load HKU\CrossOSTempUser "$dat" 2>$null
        if ($LASTEXITCODE -eq 0) {
            Write-Host ("Applying tweaks to existing user profile: " + $_.LocalPath)
            Apply-TweaksToRoot "HKU\CrossOSTempUser"
            reg unload HKU\CrossOSTempUser 2>$null | Out-Null
        }
    }
}
Write-Host "System-wide Windows Explorer & OS tweaks applied."
"""
            return self._run_subprocess(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                sid,
                env={"CROSSOS_TWEAKS": reg_json},
            )

        if OS_KEY == "linux":
            rc = 0
            if "lin_win_switcher" in tweaks:
                if tweaks["lin_win_switcher"]:
                    script = str(REPO_ROOT / "lin" / "settings" / "admin_set_windows_taskswitcher.sh")
                    rc = self._run_subprocess(["bash", script], sid) or rc
                else:
                    cmd = """
rm -f /etc/dconf/db/local.d/00-windows-alt-tab
command -v dconf >/dev/null 2>&1 && dconf update || true
echo "Disabled system-wide GNOME Windows-style Alt+Tab override."
"""
                    rc = self._run_subprocess(["bash", "-c", cmd], sid) or rc
            if "lin_filemgr_tree_view" in tweaks:
                enabled = bool(tweaks["lin_filemgr_tree_view"])
                bval = "true" if enabled else "false"
                vmode = "list-view" if enabled else "icon-view"
                cmd = f"""
# KDE Dolphin: Folders left tree panel (auto-follows active directory) + Expandable Folders
KWC=$(command -v kwriteconfig6 || command -v kwriteconfig5 || true)
if [ -n "$KWC" ]; then
    install -d -m 0755 /etc/skel/.config
    "$KWC" --file /etc/skel/.config/dolphinrc --group General --key ShowFoldersPanel --type bool {bval}
    "$KWC" --file /etc/skel/.config/dolphinrc --group FoldersPanel --key LimitFoldersPanelToHome --type bool false
    "$KWC" --file /etc/skel/.config/dolphinrc --group DetailsMode --key ExpandableFolders --type bool {bval}
    while IFS=: read -r uname _ uid gid _ hdir _; do
        if [ "$uid" -ge 1000 ] && [ "$uname" != "nobody" ] && [ -d "$hdir" ]; then
            install -d -o "$uid" -g "$gid" -m 0755 "$hdir/.config"
            sudo -H -u "$uname" "$KWC" --file "$hdir/.config/dolphinrc" --group General --key ShowFoldersPanel --type bool {bval}
            sudo -H -u "$uname" "$KWC" --file "$hdir/.config/dolphinrc" --group FoldersPanel --key LimitFoldersPanelToHome --type bool false
            sudo -H -u "$uname" "$KWC" --file "$hdir/.config/dolphinrc" --group DetailsMode --key ExpandableFolders --type bool {bval}
        fi
    done < /etc/passwd
fi
# GNOME Files (Nautilus): expandable list tree view
if command -v dconf >/dev/null 2>&1 || [ -d /usr/share/gnome-shell ]; then
    install -d -m 0755 /etc/dconf/profile /etc/dconf/db/local.d
    [ -f /etc/dconf/profile/user ] || printf "user-db:user\nsystem-db:local\n" > /etc/dconf/profile/user
    if [ "{'1' if enabled else '0'}" = "1" ]; then
        printf "[org/gnome/nautilus/list-view]\nuse-tree-view=true\n\n[org/gnome/nautilus/preferences]\ndefault-folder-viewer='list-view'\n" > /etc/dconf/db/local.d/01-nautilus-treeview
    else
        rm -f /etc/dconf/db/local.d/01-nautilus-treeview
    fi
    command -v dconf >/dev/null 2>&1 && dconf update || true
fi
echo "Applied Linux file manager tree view ({bval}) for all users."
"""
                rc = self._run_subprocess(["bash", "-c", cmd], sid) or rc
            if "os_dark_mode" in tweaks:
                enabled = bool(tweaks["os_dark_mode"])
                scheme = "prefer-dark" if enabled else "default"
                kde_scheme = "BreezeDark" if enabled else "BreezeLight"
                cmd = f"""
if command -v dconf >/dev/null 2>&1 || [ -d /usr/share/gnome-shell ]; then
    install -d -m 0755 /etc/dconf/profile /etc/dconf/db/local.d
    [ -f /etc/dconf/profile/user ] || printf "user-db:user\nsystem-db:local\n" > /etc/dconf/profile/user
    printf "[org/gnome/desktop/interface]\ncolor-scheme='{scheme}'\n" > /etc/dconf/db/local.d/02-dark-mode
    command -v dconf >/dev/null 2>&1 && dconf update || true
fi
KWC=$(command -v kwriteconfig6 || command -v kwriteconfig5 || true)
if [ -n "$KWC" ]; then
    install -d -m 0755 /etc/skel/.config
    "$KWC" --file /etc/skel/.config/kdeglobals --group General --key ColorScheme "{kde_scheme}"
fi
while IFS=: read -r uname _ uid _ _ hdir _; do
    if [ "$uid" -ge 1000 ] && [ "$uname" != "nobody" ] && [ -d "$hdir" ]; then
        command -v gsettings >/dev/null 2>&1 && sudo -H -u "$uname" dbus-launch gsettings set org.gnome.desktop.interface color-scheme '{scheme}' 2>/dev/null || true
        command -v plasma-apply-colorscheme >/dev/null 2>&1 && sudo -H -u "$uname" plasma-apply-colorscheme "{kde_scheme}" 2>/dev/null || true
    fi
done < /etc/passwd
echo "Applied Linux dark mode ({scheme}/{kde_scheme}) for all users."
"""
                rc = self._run_subprocess(["bash", "-c", cmd], sid) or rc
            return rc

        if OS_KEY == "macos":
            rc = 0
            # Ensure every local user (including newly created accounts that haven't logged in yet)
            # has an initialized home/Library/Preferences dir so defaults writes persist immediately.
            prep_cmd = """
for user in $(dscl . list /Users UniqueID | awk '$2 >= 501 && $1 != "nobody" && $1 !~ /^_/ {print $1}'); do
    uhome=$(dscl . -read "/Users/$user" NFSHomeDirectory 2>/dev/null | awk '{print $2}')
    [ -z "$uhome" ] && uhome="/Users/$user"
    if ! sudo test -d "$uhome/Library/Preferences"; then
        sudo createhomedir -c -u "$user" >/dev/null 2>&1 || true
        sudo mkdir -p "$uhome/Library/Preferences"
        sudo chown -R "$user:staff" "$uhome/Library" 2>/dev/null || true
    fi
done
"""
            self._run_subprocess(["bash", "-c", prep_cmd], sid)

            if "mac_win_switcher" in tweaks:
                cfg_script = str(REPO_ROOT / "mac" / "settings" / "admin_configure_alttab.sh")
                if tweaks["mac_win_switcher"]:
                    if not Path("/Applications/AltTab.app").is_dir():
                        inst_script = str(REPO_ROOT / "mac" / "installers" / "install_app_alttab.sh")
                        rc = self._run_subprocess(["bash", inst_script], sid) or rc
                    rc = self._run_subprocess(["bash", cfg_script], sid) or rc
                else:
                    rc = self._run_subprocess(["bash", cfg_script, "--disable"], sid) or rc
            if "mac_scroll_windows" in tweaks:
                if tweaks["mac_scroll_windows"]:
                    script = str(REPO_ROOT / "mac" / "settings" / "admin_mouse_scroll_windows.sh")
                    rc = self._run_subprocess(["bash", script], sid) or rc
                else:
                    cmd = """
sudo defaults write /Library/Preferences/.GlobalPreferences com.apple.swipescrolldirection -bool true
sudo chmod 0644 /Library/Preferences/.GlobalPreferences.plist 2>/dev/null || true
for user in $(dscl . list /Users UniqueID | awk '$2 >= 501 && $1 != "nobody" && $1 !~ /^_/ {print $1}'); do
    sudo -H -u "$user" defaults write NSGlobalDomain com.apple.swipescrolldirection -bool true
    sudo killall -u "$user" cfprefsd 2>/dev/null || true
done
"""
                    rc = self._run_subprocess(["bash", "-c", cmd], sid) or rc
            if "mac_autohide_menubar" in tweaks:
                if tweaks["mac_autohide_menubar"]:
                    script = str(REPO_ROOT / "mac" / "settings" / "admin_autohide_menubar.sh")
                    rc = self._run_subprocess(["bash", script], sid) or rc
                else:
                    cmd = """
sudo defaults write /Library/Preferences/.GlobalPreferences _HIHideMenuBar -bool false
sudo chmod 0644 /Library/Preferences/.GlobalPreferences.plist 2>/dev/null || true
for user in $(dscl . list /Users UniqueID | awk '$2 >= 501 && $1 != "nobody" && $1 !~ /^_/ {print $1}'); do
    sudo -H -u "$user" defaults write NSGlobalDomain _HIHideMenuBar -bool false
    sudo killall -u "$user" cfprefsd 2>/dev/null || true
done
"""
                    rc = self._run_subprocess(["bash", "-c", cmd], sid) or rc
            if "mac_finder_tree_view" in tweaks:
                enabled = bool(tweaks["mac_finder_tree_view"])
                bval = "true" if enabled else "false"
                view = "Nlsv" if enabled else "icnv"
                cmd = f"""
sudo defaults write /Library/Preferences/.GlobalPreferences AppleShowAllExtensions -bool {bval}
sudo chmod 0644 /Library/Preferences/.GlobalPreferences.plist 2>/dev/null || true
for user in $(dscl . list /Users UniqueID | awk '$2 >= 501 && $1 != "nobody" && $1 !~ /^_/ {{print $1}}'); do
    sudo -H -u "$user" defaults write com.apple.finder FXPreferredViewStyle -string "{view}"
    sudo -H -u "$user" defaults write com.apple.finder _FXSortFoldersFirst -bool {bval}
    sudo -H -u "$user" defaults write com.apple.finder ShowPathbar -bool {bval}
    sudo -H -u "$user" defaults write com.apple.finder ShowStatusBar -bool {bval}
    sudo -H -u "$user" defaults write com.apple.finder ShowSidebar -bool {bval}
    sudo -H -u "$user" defaults write NSGlobalDomain AppleShowAllExtensions -bool {bval}
    sudo killall -u "$user" cfprefsd 2>/dev/null || true
done
killall Finder 2>/dev/null || true
echo "Applied macOS Finder Expandable List view, Folders-on-Top, Path Bar, Status Bar & file extensions ({bval}) for all users."
"""
                rc = self._run_subprocess(["bash", "-c", cmd], sid) or rc
            if "os_dark_mode" in tweaks:
                enabled = bool(tweaks["os_dark_mode"])
                if enabled:
                    cmd = """
sudo defaults write /Library/Preferences/.GlobalPreferences AppleInterfaceStyle -string "Dark"
sudo chmod 0644 /Library/Preferences/.GlobalPreferences.plist 2>/dev/null || true
for user in $(dscl . list /Users UniqueID | awk '$2 >= 501 && $1 != "nobody" && $1 !~ /^_/ {print $1}'); do
    sudo -H -u "$user" defaults write NSGlobalDomain AppleInterfaceStyle -string "Dark"
    sudo killall -u "$user" cfprefsd 2>/dev/null || true
done
echo "Enabled macOS Dark Mode for all users."
"""
                else:
                    cmd = """
sudo defaults delete /Library/Preferences/.GlobalPreferences AppleInterfaceStyle 2>/dev/null || true
sudo chmod 0644 /Library/Preferences/.GlobalPreferences.plist 2>/dev/null || true
for user in $(dscl . list /Users UniqueID | awk '$2 >= 501 && $1 != "nobody" && $1 !~ /^_/ {print $1}'); do
    sudo -H -u "$user" defaults delete NSGlobalDomain AppleInterfaceStyle 2>/dev/null || true
    sudo killall -u "$user" cfprefsd 2>/dev/null || true
done
echo "Reset macOS appearance to Light Mode for all users."
"""
                rc = self._run_subprocess(["bash", "-c", cmd], sid) or rc
            if "mac_fast_keyboard" in tweaks:
                enabled = bool(tweaks["mac_fast_keyboard"])
                kr = "2" if enabled else "6"
                ikr = "15" if enabled else "25"
                pah = "false" if enabled else "true"
                sq = "false" if enabled else "true"
                cmd = f"""
for user in $(dscl . list /Users UniqueID | awk '$2 >= 501 && $1 != "nobody" && $1 !~ /^_/ {{print $1}}'); do
    sudo -H -u "$user" defaults write NSGlobalDomain KeyRepeat -int {kr}
    sudo -H -u "$user" defaults write NSGlobalDomain InitialKeyRepeat -int {ikr}
    sudo -H -u "$user" defaults write NSGlobalDomain ApplePressAndHoldEnabled -bool {pah}
    sudo -H -u "$user" defaults write NSGlobalDomain NSAutomaticQuoteSubstitutionEnabled -bool {sq}
    sudo -H -u "$user" defaults write NSGlobalDomain NSAutomaticDashSubstitutionEnabled -bool {sq}
    sudo killall -u "$user" cfprefsd 2>/dev/null || true
done
echo "Applied macOS keyboard repeat & smart quotes/dashes tweak (enabled={enabled})."
"""
                rc = self._run_subprocess(["bash", "-c", cmd], sid) or rc
            return rc
        return 0

    def _execute_win_user_avatar(self, uname: str, sid_str: str, avatar_path: str, sid: str) -> int:
        if not avatar_path or not os.path.isfile(avatar_path):
            self.log(f"Error: User picture file not found: {avatar_path}", sid)
            return 1
        ps = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$uname = $env:CROSSOS_AV_USER
$sid = $env:CROSSOS_AV_SID
$src = $env:CROSSOS_AV_SRC
if (-not $sid) {
    $sid = (Get-LocalUser -Name $uname).SID.Value
}
$dir = Join-Path "C:\ProgramData\crossos_setup\avatars" $uname
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$img = [System.Drawing.Image]::FromFile($src)
try {
    $side = [Math]::Min($img.Width, $img.Height)
    $cx = [int](($img.Width - $side) / 2)
    $cy = [int](($img.Height - $side) / 2)
    $regPath = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\AccountPicture\Users\$sid"
    New-Item -Path $regPath -Force | Out-Null
    foreach ($sz in @(32, 40, 48, 64, 96, 192, 208, 240, 424, 448, 1080)) {
        $bmp = New-Object System.Drawing.Bitmap($sz, $sz)
        $g = [System.Drawing.Graphics]::FromImage($bmp)
        $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $g.DrawImage($img, (New-Object System.Drawing.Rectangle(0, 0, $sz, $sz)), (New-Object System.Drawing.Rectangle($cx, $cy, $side, $side)), [System.Drawing.GraphicsUnit]::Pixel)
        $g.Dispose()
        $outFile = Join-Path $dir ("avatar_{0}.jpg" -f $sz)
        $bmp.Save($outFile, [System.Drawing.Imaging.ImageFormat]::Jpeg)
        $bmp.Dispose()
        Set-ItemProperty -Path $regPath -Name ("Image{0}" -f $sz) -Value $outFile -Type String
    }
} finally {
    $img.Dispose()
}
icacls "C:\ProgramData\crossos_setup\avatars" /grant "*S-1-5-32-545:(OI)(CI)(RX)" | Out-Null
Write-Host "User picture registered for $uname ($sid) in $dir"
"""
        return self._run_subprocess(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
            sid,
            env={"CROSSOS_AV_USER": uname, "CROSSOS_AV_SID": sid_str, "CROSSOS_AV_SRC": avatar_path},
        )

    def _win_privacy_reg_commands(self, root_key: str, privacy_options: list[str]) -> list[str]:
        """Generate per-user Windows registry commands for privacy & first-login skip options."""
        opts = set(privacy_options or [])
        cmds: list[str] = []
        if "win_skip_oobe_privacy" in opts:
            cdm = f"{root_key}\\Software\\Microsoft\\Windows\\CurrentVersion\\ContentDeliveryManager"
            cmds.extend([
                f'reg add "{root_key}\\Software\\Microsoft\\Windows\\CurrentVersion\\UserProfileEngagement" /v "ScoobeSystemSettingEnabled" /t REG_DWORD /d 0 /f >nul',
                f'reg add "{cdm}" /v "SubscribedContent-310093Enabled" /t REG_DWORD /d 0 /f >nul',
                f'reg add "{cdm}" /v "SubscribedContent-338389Enabled" /t REG_DWORD /d 0 /f >nul',
                f'reg add "{cdm}" /v "SubscribedContent-338393Enabled" /t REG_DWORD /d 0 /f >nul',
                f'reg add "{cdm}" /v "SubscribedContent-353694Enabled" /t REG_DWORD /d 0 /f >nul',
                f'reg add "{cdm}" /v "SubscribedContent-353696Enabled" /t REG_DWORD /d 0 /f >nul',
                f'reg add "{cdm}" /v "SilentInstalledAppsEnabled" /t REG_DWORD /d 0 /f >nul',
                f'reg add "{cdm}" /v "SystemPaneSuggestionsEnabled" /t REG_DWORD /d 0 /f >nul',
            ])
        if "win_disable_ads_telemetry" in opts:
            cmds.extend([
                f'reg add "{root_key}\\Software\\Microsoft\\Windows\\CurrentVersion\\AdvertisingInfo" /v "Enabled" /t REG_DWORD /d 0 /f >nul',
                f'reg add "{root_key}\\Software\\Microsoft\\Windows\\CurrentVersion\\Privacy" /v "TailoredExperiencesWithDiagnosticDataEnabled" /t REG_DWORD /d 0 /f >nul',
                f'reg add "{root_key}\\Software\\Microsoft\\Siuf\\Rules" /v "NumberOfSIUFInPeriod" /t REG_DWORD /d 0 /f >nul',
            ])
        if "win_disable_location" in opts:
            cmds.append(f'reg add "{root_key}\\Software\\Microsoft\\Windows\\CurrentVersion\\CapabilityAccessManager\\ConsentStore\\location" /v "Value" /t REG_SZ /d "Deny" /f >nul')
        if "win_disable_speech_inking" in opts:
            cmds.extend([
                f'reg add "{root_key}\\Software\\Microsoft\\Speech_OneCore\\Settings\\OnlineSpeechPrivacy" /v "HasAccepted" /t REG_DWORD /d 0 /f >nul',
                f'reg add "{root_key}\\Software\\Microsoft\\InputPersonalization" /v "RestrictImplicitInkCollection" /t REG_DWORD /d 1 /f >nul',
                f'reg add "{root_key}\\Software\\Microsoft\\InputPersonalization" /v "RestrictImplicitTextCollection" /t REG_DWORD /d 1 /f >nul',
                f'reg add "{root_key}\\Software\\Microsoft\\InputPersonalization\\TrainedDataStore" /v "HarvestContacts" /t REG_DWORD /d 0 /f >nul',
                f'reg add "{root_key}\\Software\\Microsoft\\Personalization\\Settings" /v "AcceptedPrivacyPolicy" /t REG_DWORD /d 0 /f >nul',
            ])
        if "win_disable_activity_tracking" in opts:
            cmds.append(f'reg add "{root_key}\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\Advanced" /v "Start_TrackProgs" /t REG_DWORD /d 0 /f >nul')
        return cmds

    def _execute_win_user_tasks(self, spec: dict, sid: str) -> int:
        uname = spec["username"]
        tasks = spec.get("tasks") or []
        privacy_options = [p for p in (spec.get("privacy_options") or []) if isinstance(p, str) and p.strip()]
        tweak_overrides = spec.get("tweak_overrides") or {}
        avatar_path = (spec.get("avatar_path") or "").strip()
        wallpaper_path = (spec.get("wallpaper_path") or "").strip()
        is_current = spec["is_current"]

        # Apply machine-level Windows OOBE/Telemetry/Activity policies immediately when selected
        if privacy_options:
            mach_cmds: list[str] = []
            if "win_skip_oobe_privacy" in privacy_options:
                mach_cmds.extend([
                    r'reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\OOBE" /v "DisablePrivacyExperience" /t REG_DWORD /d 1 /f >nul',
                    r'reg add "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\OOBE" /v "PrivacyConsentStatus" /t REG_DWORD /d 1 /f >nul',
                    r'reg add "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\OOBE" /v "SkipUserOOBE" /t REG_DWORD /d 1 /f >nul',
                ])
            if "win_disable_ads_telemetry" in privacy_options:
                mach_cmds.extend([
                    r'reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection" /v "AllowTelemetry" /t REG_DWORD /d 0 /f >nul',
                    r'reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection" /v "DoNotShowFeedbackNotifications" /t REG_DWORD /d 1 /f >nul',
                ])
            if "win_disable_activity_tracking" in privacy_options:
                mach_cmds.extend([
                    r'reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\System" /v "EnableActivityFeed" /t REG_DWORD /d 0 /f >nul',
                    r'reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\System" /v "PublishUserActivities" /t REG_DWORD /d 0 /f >nul',
                    r'reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\System" /v "UploadUserActivities" /t REG_DWORD /d 0 /f >nul',
                ])
            if mach_cmds:
                self._run_subprocess(["cmd", "/c", " & ".join(mach_cmds)], sid)

        if avatar_path and os.path.isfile(avatar_path):
            av_rc = self._execute_win_user_avatar(uname, spec.get("sid") or "", avatar_path, sid)
            if not tasks and not privacy_options and not tweak_overrides and not wallpaper_path and not (spec.get("git_name") or "").strip() and not (spec.get("git_email") or "").strip():
                return av_rc
        elif avatar_path:
            self.log(f"Warning: User picture file not found: {avatar_path}", sid)
            if not tasks and not privacy_options and not tweak_overrides and not wallpaper_path and not (spec.get("git_name") or "").strip() and not (spec.get("git_email") or "").strip():
                return 1

        # Stage reusable scripts & wallpapers in C:\ProgramData\crossos_setup so standard users can read/execute them
        stage_dir = Path(r"C:\ProgramData\crossos_setup")
        tasks_dir = stage_dir / "user_tasks"
        wp_dir = stage_dir / "wallpapers"
        stage_dir.mkdir(parents=True, exist_ok=True)
        tasks_dir.mkdir(parents=True, exist_ok=True)
        wp_dir.mkdir(parents=True, exist_ok=True)

        for src, dst_name in (
            (REPO_ROOT / "win" / "user_dev_install.bat", "user_dev_install.bat"),
            (REPO_ROOT / "winuser_account_debloat.bat", "winuser_account_debloat.bat"),
        ):
            if src.exists():
                shutil.copy2(src, stage_dir / dst_name)

        staged_wp = ""
        if wallpaper_path and os.path.isfile(wallpaper_path):
            ext = Path(wallpaper_path).suffix or ".jpg"
            dst_wp = wp_dir / f"{uname}{ext}"
            shutil.copy2(wallpaper_path, dst_wp)
            staged_wp = str(dst_wp)
            self.log(f"Staged wallpaper for '{uname}' at {staged_wp}", sid)
        elif wallpaper_path:
            self.log(f"Warning: Wallpaper file not found: {wallpaper_path}", sid)

        self._run_subprocess(["icacls", str(stage_dir), "/grant", "*S-1-5-32-545:(OI)(CI)(RX)"], sid)

        # Build the per-user batch script
        lines = ["@echo off", "echo Running CrossOS per-user tasks for %USERNAME%..."]

        # Per-user Explorer/OS tweak overrides
        if tweak_overrides:
            bool_map = {k: (v == "enable") for k, v in tweak_overrides.items() if v in ("enable", "disable")}
            lines.extend(self._win_tweak_reg_commands("HKEY_CURRENT_USER", bool_map))

        # Per-user Windows privacy & first-login skip options
        if privacy_options:
            lines.extend(self._win_privacy_reg_commands("HKEY_CURRENT_USER", privacy_options))

        # Per-user wallpaper
        if staged_wp:
            lines.append(f'reg add "HKEY_CURRENT_USER\\Control Panel\\Desktop" /v "Wallpaper" /t REG_SZ /d "{staged_wp}" /f >nul')
            lines.append(f'reg add "HKEY_CURRENT_USER\\Control Panel\\Desktop" /v "WallpaperStyle" /t REG_SZ /d "10" /f >nul')
            lines.append(f'powershell -NoProfile -Command "Add-Type -TypeDefinition \'using System.Runtime.InteropServices; public class Wp {{ [DllImport(\\"user32.dll\\", CharSet=CharSet.Auto)] public static extern int SystemParametersInfo(int uAction, int uParam, string lpvParam, int fuWinIni); }}\'; [Wp]::SystemParametersInfo(20, 0, \'{staged_wp}\', 3)" >nul 2>&1')

        # Per-user Git identity
        git_name = (spec.get("git_name") or "").strip().replace('"', "")
        git_email = (spec.get("git_email") or "").strip().replace('"', "")
        if git_name or git_email:
            lines.append('set "GIT_EXE=git"')
            lines.append('if exist "C:\\Program Files\\Git\\cmd\\git.exe" set "GIT_EXE=C:\\Program Files\\Git\\cmd\\git.exe"')
            if git_name:
                lines.append(f'"%GIT_EXE%" config --global user.name "{git_name}"')
            if git_email:
                lines.append(f'"%GIT_EXE%" config --global user.email "{git_email}"')

        if "win_user_debloat" in tasks:
            lines.append(r'if exist "C:\ProgramData\crossos_setup\winuser_account_debloat.bat" call "C:\ProgramData\crossos_setup\winuser_account_debloat.bat"')
        if "user_dev_install" in tasks:
            lines.append(r'if exist "C:\ProgramData\crossos_setup\user_dev_install.bat" call "C:\ProgramData\crossos_setup\user_dev_install.bat"')

        step_tag = re.sub(r"[^A-Za-z0-9_-]", "_", str(spec.get("step_tag") or "").strip())
        if step_tag:
            step_bat = tasks_dir / f"{uname}__{step_tag}.bat"
            step_bat.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
            self._run_subprocess(["icacls", str(step_bat), "/grant", "*S-1-5-32-545:(RX)"], sid)
            if is_current:
                self.log(f"Running per-user step '{step_tag}' immediately for current user '{uname}'...", sid)
                return self._run_subprocess(["cmd", "/c", str(step_bat)], sid)
            # Modular dispatcher so multiple individual per-user steps all run on first login without clobbering each other
            dispatch_lines = [
                "@echo off",
                "echo Running CrossOS per-user tasks for %USERNAME%...",
                f'for %%F in ("C:\\ProgramData\\crossos_setup\\user_tasks\\{uname}__*.bat") do call "%%~fF"',
            ]
            user_bat = tasks_dir / f"{uname}.bat"
            user_bat.write_text("\r\n".join(dispatch_lines) + "\r\n", encoding="utf-8")
            self._run_subprocess(["icacls", str(user_bat), "/grant", "*S-1-5-32-545:(RX)"], sid)
        else:
            user_bat = tasks_dir / f"{uname}.bat"
            user_bat.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
            self._run_subprocess(["icacls", str(user_bat), "/grant", "*S-1-5-32-545:(RX)"], sid)
            if is_current:
                self.log(f"Running per-user script immediately for current user '{uname}'...", sid)
                return self._run_subprocess(["cmd", "/c", str(user_bat)], sid)

        # For other users: stage a generic dispatcher in Default\NTUSER.DAT (for brand-new profiles)
        # AND directly in the user's own hive if their profile already exists!
        dispatcher_cmd = r'cmd /c if exist "C:\ProgramData\crossos_setup\user_tasks\%USERNAME%.bat" call "C:\ProgramData\crossos_setup\user_tasks\%USERNAME%.bat"'
        ps_hook = f"""
$uname = $env:CROSSOS_TARGET_USER
$sid = $env:CROSSOS_TARGET_SID
$homePath = $env:CROSSOS_TARGET_HOME
$cmd = $env:CROSSOS_DISPATCH_CMD

# 1. If user already has an active loaded hive in HKU\\<SID>, register RunOnce directly
if ($sid -and (Test-Path ("Registry::HKEY_USERS\\" + $sid))) {{
    reg add ("HKU\\" + $sid + "\\Software\\Microsoft\\Windows\\CurrentVersion\\RunOnce") /f /t REG_SZ /v "CrossOSUserSetup" /d ('cmd /c "C:\\ProgramData\\crossos_setup\\user_tasks\\' + $uname + '.bat"') | Out-Null
    Write-Host ("Registered RunOnce directly in loaded hive for " + $uname)
}} elseif ($homePath -and (Test-Path (Join-Path $homePath "NTUSER.DAT"))) {{
    $dat = Join-Path $homePath "NTUSER.DAT"
    reg load HKU\\CrossOSTargetUser "$dat" 2>$null
    if ($LASTEXITCODE -eq 0) {{
        reg add "HKU\\CrossOSTargetUser\\Software\\Microsoft\\Windows\\CurrentVersion\\RunOnce" /f /t REG_SZ /v "CrossOSUserSetup" /d ('cmd /c "C:\\ProgramData\\crossos_setup\\user_tasks\\' + $uname + '.bat"') | Out-Null
        reg unload HKU\\CrossOSTargetUser 2>$null | Out-Null
        Write-Host ("Registered RunOnce in NTUSER.DAT for existing profile " + $uname)
    }}
}} else {{
    # 2. Newly created user (profile not initialized yet): install per-username dispatcher in Default User hive
    reg load HKU\\CrossOSDefaultUser "C:\\Users\\Default\\NTUSER.DAT" 2>$null
    if ($LASTEXITCODE -eq 0) {{
        reg add "HKU\\CrossOSDefaultUser\\Software\\Microsoft\\Windows\\CurrentVersion\\RunOnce" /f /t REG_SZ /v "CrossOSUserSetup" /d $cmd | Out-Null
        reg unload HKU\\CrossOSDefaultUser 2>$null | Out-Null
        Write-Host ("Staged first-login per-user dispatcher in Default User hive for " + $uname)
    }} else {{
        Write-Host "Warning: Could not load Default User registry hive."
        exit 1
    }}
}}
"""
        return self._run_subprocess(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_hook],
            sid,
            env={
                "CROSSOS_TARGET_USER": uname,
                "CROSSOS_TARGET_SID": spec.get("sid", ""),
                "CROSSOS_TARGET_HOME": spec.get("home", ""),
                "CROSSOS_DISPATCH_CMD": dispatcher_cmd,
            },
        )

    def _sudo_keepalive_loop(self, stop_event: threading.Event) -> None:
        if OS_KEY not in ("linux", "macos") or os.geteuid() == 0:
            return
        while not stop_event.wait(45):
            run_quick(["sudo", "-n", "true"], timeout=5)

    def _trigger_post_power_action(self, action: str) -> None:
        countdown_s = 30
        self._power_cancel_event.clear()
        self.log(f"Post-run power action '{action}' will execute in {countdown_s} seconds (cancellable in UI)...")
        for rem in range(countdown_s, 0, -1):
            if self._power_cancel_event.is_set():
                with self._lock:
                    self.power_countdown = None
                return
            with self._lock:
                self.power_countdown = {"action": action, "seconds_left": rem}
            self.emit("power_countdown", {"action": action, "seconds_left": rem})
            if self._power_cancel_event.wait(1.0):
                with self._lock:
                    self.power_countdown = None
                return

        with self._lock:
            self.power_countdown = {"action": action, "seconds_left": 0}
        self.emit("power_countdown", {"action": action, "seconds_left": 0})
        ok, msg = execute_os_power_action(action)
        self.log(f"Power action ({action}): {msg}")
        if not ok:
            with self._lock:
                self.power_countdown = None
            self.emit("power_cancelled", {"message": msg})

    def _run_worker(self) -> None:
        self._inhibitor.start()
        stop_ka = threading.Event()
        ka_thread = threading.Thread(target=self._sudo_keepalive_loop, args=(stop_ka,), daemon=True)
        ka_thread.start()

        log_path = self._open_run_log(self._sys_meta, len(self.steps))
        self.emit("run_started", self.get_state())
        self.log(f"=== CrossOS Setup started ({len(self.steps)} steps) ===")
        self.log(f"Persistent log file: {log_path}")

        run_t0 = time.monotonic()
        try:
            for idx, step in enumerate(self.steps):
                if self.cancel_requested:
                    step["status"] = "cancelled"
                    self.emit("step_update", {"index": idx, "step": {k: v for k, v in step.items() if k != "_exec"}})
                    continue

                step["status"] = "running"
                t0 = time.monotonic()
                self.emit("step_update", {"index": idx, "step": {k: v for k, v in step.items() if k != "_exec"}})
                self.log(f"--- [{idx + 1}/{len(self.steps)}] {step['title']} ---", step["id"])

                try:
                    rc = self._execute_step(step)
                except Exception as exc:
                    self.log(f"ERROR: {exc}", step["id"])
                    rc = 1

                step["duration_s"] = round(time.monotonic() - t0, 1)
                step["exit_code"] = rc
                if self.cancel_requested and rc != 0:
                    step["status"] = "cancelled"
                else:
                    step["status"] = "done" if rc == 0 else "failed"
                if step["status"] == "done":
                    try:
                        _record_step_receipt(step)
                    except Exception:
                        pass

                self.log(
                    f"--- Finished '{step['title']}' ({step['status']}, exit={rc}, {step['duration_s']}s) ---",
                    step["id"],
                )
                self.emit("step_update", {"index": idx, "step": {k: v for k, v in step.items() if k != "_exec"}})
        finally:
            stop_ka.set()
            self._inhibitor.stop()
            total_s = round(time.monotonic() - run_t0, 1)
            done_n = sum(1 for s in self.steps if s.get("status") == "done")
            fail_n = sum(1 for s in self.steps if s.get("status") == "failed")
            canc_n = sum(1 for s in self.steps if s.get("status") == "cancelled")

            summary_lines = [
                "========================================================================",
                f"Finished:     {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} (total {total_s}s)",
                f"SUMMARY:      {done_n} succeeded, {fail_n} failed, {canc_n} cancelled (of {len(self.steps)} steps)",
                "------------------------------------------------------------------------",
            ]
            for idx, s in enumerate(self.steps, 1):
                summary_lines.append(
                    f"  {idx:02d}. [{str(s.get('status', '')).upper():9s}] exit={s.get('exit_code')} ({s.get('duration_s')}s)  {s.get('title')}"
                )
            summary_lines.append("========================================================================")

            self.log(f"=== CrossOS Setup finished ({done_n} ok, {fail_n} failed, {canc_n} cancelled in {total_s}s) ===")
            self.log(f"Log saved to: {log_path}")

            with self._lock:
                self.running = False
                self.total_duration_s = total_s
                self.finished_at = int(time.time() * 1000)
                action = self.post_action
                only_ok = self.power_only_on_success
                was_cancelled = self.cancel_requested

            should_power = (
                action in ("standby", "shutdown")
                and not was_cancelled
                and (not only_ok or fail_n == 0)
            )
            if action in ("standby", "shutdown") and not should_power:
                reason = "run was cancelled" if was_cancelled else "one or more steps failed and 'Only if all succeed' is enabled"
                self.log(f"Skipping post-run power action '{action}' because {reason}.")
                summary_lines.append(f"Power Action: skipped ({reason})")
            elif should_power:
                summary_lines.append(f"Power Action: scheduled '{action}' (30s countdown)")

            # Flush & fsync log completely BEFORE any standby/shutdown occurs!
            self._close_run_log(summary_lines)
            self.emit("run_finished", self.get_state())

            if should_power:
                threading.Thread(target=self._trigger_post_power_action, args=(action,), daemon=True).start()


# ---------------------------------------------------------------------------
# Local HTTP Server (Strict 127.0.0.1 + Per-Session Token Auth + SSE)
# ---------------------------------------------------------------------------

class CrossOSState:
    def __init__(self, token: str, port: int = 0) -> None:
        self.token = token
        self.port = port
        self.server = None
        self.runner = JobRunner()
        self.sys_info: dict = {}
        self.catalog: list[dict] = []
        self.snaps: dict = {}
        self.users: list[dict] = []
        self.user_tasks: list[dict] = []
        self.user_privacy_options: list[dict] = []
        self.os_tweaks: list[dict] = []
        self.dock_state: dict = {}
        self.profile: dict = default_profile()
        self.profile_exists: bool = False
        self.profile_diff: dict = {}
        self.update_info: dict = {"checked": False, "available": False, "local_sha": get_local_commit_sha()[:7], "remote_sha": "", "remote_message": "", "error": ""}
        self._scan_lock = threading.Lock()
        self.rescan()
        # Non-blocking background check for repo updates on GitHub
        threading.Thread(target=self.refresh_update_status, daemon=True).start()

    def refresh_update_status(self) -> dict:
        info = check_repo_update()
        self.update_info = info
        self.runner.emit("update_status", info)
        return info

    def rescan(self) -> dict:
        with self._scan_lock:
            self.sys_info = get_system_info()
            scanner = InstalledScanner()
            self.catalog = build_catalog(self.sys_info, scanner)
            self.snaps = inspect_snaps()
            self.users = list_local_users()
            self.user_tasks = get_user_tasks_catalog(self.sys_info)
            self.user_privacy_options = get_user_privacy_catalog()
            self.os_tweaks = get_os_tweaks_catalog(self.sys_info, scanner)
            self.dock_state = inspect_dock_state(self.catalog)
            self.profile, self.profile_exists = load_profile()
            self.profile_diff = compute_profile_diff(
                self.profile, self.sys_info, self.catalog, self.os_tweaks, self.dock_state, self.users, self.snaps
            )
            return self.public_snapshot()

    def refresh_profile_diff(self) -> dict:
        self.profile_diff = compute_profile_diff(
            self.profile, self.sys_info, self.catalog, self.os_tweaks, self.dock_state, self.users, self.snaps
        )
        return self.profile_diff

    def public_snapshot(self) -> dict:
        return {
            "system": self.sys_info,
            "catalog": [{k: v for k, v in item.items() if k != "_exec"} for item in self.catalog],
            "snaps": self.snaps,
            "users": self.users,
            "user_tasks": self.user_tasks,
            "user_privacy_options": self.user_privacy_options,
            "os_tweaks": self.os_tweaks,
            "dock_state": self.dock_state,
            "profile": self.profile,
            "profile_exists": self.profile_exists,
            "profile_dir": str(PROFILE_DIR),
            "profile_diff": self.profile_diff,
            "job": self.runner.get_state(),
            "saved_logs": list_saved_logs(),
            "logs_dir": str(LOGS_DIR),
            "update": self.update_info,
        }


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_handler(state: CrossOSState):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            # Keep terminal output clean; only log errors if needed
            pass

        def _check_host(self) -> bool:
            host = (self.headers.get("Host") or "").split(":")[0].lower()
            return host in ("127.0.0.1", "localhost", "")

        def _check_token(self, query_params: dict) -> bool:
            hdr_tok = self.headers.get("X-CrossOS-Token", "")
            qs_tok = (query_params.get("token") or [""])[0]
            return secrets.compare_digest(hdr_tok, state.token) or secrets.compare_digest(qs_tok, state.token)

        def _send_json(self, payload: dict, status: int = 200) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_file(self, path: Path, content_type: str) -> None:
            if not path.exists() or not path.is_file():
                self.send_error(404)
                return
            data = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def do_GET(self) -> None:
            if not self._check_host():
                self.send_error(403, "Forbidden host")
                return
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            route = parsed.path

            if route in ("/", "/index.html"):
                self._send_file(APP_DIR / "index.html", "text/html; charset=utf-8")
                return
            if route == "/styles.css":
                self._send_file(APP_DIR / "styles.css", "text/css; charset=utf-8")
                return
            if route == "/app.js":
                self._send_file(APP_DIR / "app.js", "application/javascript; charset=utf-8")
                return

            if route.startswith("/api/"):
                if not self._check_token(qs):
                    self._send_json({"error": "Invalid or missing session token"}, status=401)
                    return

                if route == "/api/state":
                    self._send_json(state.public_snapshot())
                    return

                if route == "/api/update/status":
                    self._send_json(state.update_info)
                    return

                if route == "/api/users/ssh-key":
                    uname = (qs.get("username") or [""])[0].strip()
                    self._send_json(get_user_ssh_key(uname, state.users))
                    return

                if route == "/api/files/browse":
                    d = (qs.get("dir") or [""])[0]
                    self._send_json(browse_wallpaper_dir(d))
                    return

                if route == "/api/profile/export-zip":
                    zdata = export_profile_zip(state.profile)
                    raw_name = str((state.profile or {}).get("name") or "default").strip()
                    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", raw_name).strip("-").lower() or "default"
                    fname = f"crossos-profile-{slug}-{datetime.now().strftime('%Y%m%d')}.zip"
                    self.send_response(200)
                    self.send_header("Content-Type", "application/zip")
                    self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
                    self.send_header("Content-Length", str(len(zdata)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(zdata)
                    return

                if route == "/api/files/image":
                    img_p = resolve_profile_asset((qs.get("path") or [""])[0])
                    p = Path(img_p) if img_p else None
                    if not p or not p.is_file() or p.suffix.lower() not in IMAGE_EXTS or p.stat().st_size > 25 * 1024 * 1024:
                        self.send_error(404)
                        return
                    ctype = {
                        ".jpg": "image/jpeg",
                        ".jpeg": "image/jpeg",
                        ".png": "image/png",
                        ".webp": "image/webp",
                        ".bmp": "image/bmp",
                    }.get(p.suffix.lower(), "application/octet-stream")
                    self._send_file(p, ctype)
                    return

                if route == "/api/log":
                    if state.runner.current_log_file and Path(state.runner.current_log_file).is_file():
                        p = Path(state.runner.current_log_file)
                        text = p.read_bytes()
                        dl_name = p.name
                    else:
                        text = "\n".join(state.runner.logs).encode("utf-8")
                        dl_name = "crossos-setup.log"
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.send_header("Content-Disposition", f'attachment; filename="{dl_name}"')
                    self.send_header("Content-Length", str(len(text)))
                    self.end_headers()
                    self.wfile.write(text)
                    return

                if route == "/api/logs":
                    self._send_json({"logs_dir": str(LOGS_DIR), "logs": list_saved_logs()})
                    return

                if route.startswith("/api/logs/"):
                    fname = urllib.parse.unquote(route[len("/api/logs/"):])
                    if not LOG_FILENAME_RE.match(fname):
                        self._send_json({"error": "Invalid log filename"}, status=400)
                        return
                    target = (LOGS_DIR / fname).resolve()
                    if target.parent != LOGS_DIR.resolve() or not target.is_file():
                        self._send_json({"error": "Log file not found"}, status=404)
                        return
                    data = target.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    if (qs.get("download") or ["0"])[0] == "1":
                        self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data)
                    return

                if route == "/api/events":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "keep-alive")
                    self.end_headers()
                    q = state.runner.subscribe()
                    try:
                        # Send initial heartbeat + existing log tail
                        init_payload = json.dumps({"job": state.runner.get_state(), "logs": state.runner.logs[-400:]})
                        self.wfile.write(f"event: init\ndata: {init_payload}\n\n".encode("utf-8"))
                        self.wfile.flush()
                        while True:
                            try:
                                msg = q.get(timeout=15)
                                frame = f"event: {msg['event']}\ndata: {json.dumps(msg['data'])}\n\n"
                                self.wfile.write(frame.encode("utf-8"))
                                self.wfile.flush()
                            except queue.Empty:
                                self.wfile.write(b": ping\n\n")
                                self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        pass
                    finally:
                        state.runner.unsubscribe(q)
                    return

            self.send_error(404)

        def do_POST(self) -> None:
            if not self._check_host():
                self.send_error(403, "Forbidden host")
                return
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            route = parsed.path

            if not self._check_token(qs):
                self._send_json({"error": "Invalid or missing session token"}, status=401)
                return

            if route == "/api/profile/import":
                length = int(self.headers.get("Content-Length") or "0")
                if length <= 0 or length > 100 * 1024 * 1024:
                    self._send_json({"error": "Invalid upload size (max 100 MB)."}, status=400)
                    return
                raw = self.rfile.read(length)
                fname = self.headers.get("X-Filename", "") or (qs.get("filename") or [""])[0]
                ok, res = import_profile_archive(raw, fname)
                if not ok:
                    self._send_json(res, status=400)
                    return
                state.profile = res["profile"]
                state.profile_exists = True
                diff = state.refresh_profile_diff()
                self._send_json({
                    "ok": True,
                    "format": res.get("format", "zip"),
                    "imported_assets": res.get("imported_assets", 0),
                    "profile": state.profile,
                    "profile_diff": diff,
                })
                return

            if route == "/api/profile/upload-asset":
                length = int(self.headers.get("Content-Length") or "0")
                if length <= 0 or length > 25 * 1024 * 1024:
                    self._send_json({"error": "Invalid image size (max 25 MB)."}, status=400)
                    return
                raw = self.rfile.read(length)
                kind = (qs.get("kind") or ["wallpaper"])[0]
                uname = (qs.get("username") or ["user"])[0]
                fname = self.headers.get("X-Filename", "") or (qs.get("filename") or ["image.jpg"])[0]
                ok, res = import_profile_asset(kind, uname, raw_bytes=raw, filename=fname)
                self._send_json(res, status=200 if ok else 400)
                return

            try:
                body = self._read_json()
            except Exception as exc:
                self._send_json({"error": f"Invalid JSON: {exc}"}, status=400)
                return

            if route == "/api/profile":
                state.profile = save_profile(body, merge_existing=True)
                state.profile_exists = True
                diff = state.refresh_profile_diff()
                self._send_json({"ok": True, "profile": state.profile, "profile_diff": diff})
                return

            if route == "/api/profile/import-asset":
                ok, res = import_profile_asset(
                    body.get("kind", "wallpaper"),
                    body.get("username", "user"),
                    source_path=body.get("source_path", ""),
                )
                self._send_json(res, status=200 if ok else 400)
                return

            if route == "/api/scan":
                self._send_json(state.rescan())
                return

            if route == "/api/plan":
                steps = build_execution_plan(body, state.catalog, state.users)
                public_steps = [{k: v for k, v in s.items() if k != "_exec"} for s in steps]
                self._send_json({"steps": public_steps})
                return

            def _block_if_admin_locked(action_label: str = "This action") -> bool:
                if needs_gui_admin_unlock_now():
                    self._send_json(
                        {
                            "ok": False,
                            "needs_admin_unlock": True,
                            "error": f"{action_label} requires administrator privileges — enter your admin password in the unlock bar at the top first.",
                        },
                        status=403,
                    )
                    return True
                return False

            if route == "/api/run":
                steps = build_execution_plan(body, state.catalog, state.users)
                if not steps:
                    self._send_json({"error": "No steps selected."}, status=400)
                    return
                if any(s.get("needs_admin") for s in steps) and _block_if_admin_locked("Starting admin jobs"):
                    return
                ok, msg = state.runner.start_plan(
                    steps,
                    sys_info=state.sys_info,
                    post_action=body.get("post_action"),
                    power_only_on_success=body.get("power_only_on_success"),
                )
                self._send_json({"ok": ok, "message": msg, "job": state.runner.get_state()}, status=200 if ok else 409)
                return

            if route == "/api/retry-failed":
                with state.runner._lock:
                    failed_needs_admin = any(
                        s.get("needs_admin", True)
                        for s in state.runner.steps
                        if s.get("status") in ("failed", "cancelled")
                    )
                if failed_needs_admin and _block_if_admin_locked("Retrying admin jobs"):
                    return
                ok, msg = state.runner.retry_failed(
                    sys_info=state.sys_info,
                    post_action=body.get("post_action"),
                    power_only_on_success=body.get("power_only_on_success"),
                )
                self._send_json({"ok": ok, "message": msg, "job": state.runner.get_state()}, status=200 if ok else 409)
                return

            if route == "/api/power/config":
                ok, msg = state.runner.set_power_config(
                    body.get("post_action", "none"),
                    body.get("power_only_on_success"),
                )
                self._send_json({"ok": ok, "message": msg, "job": state.runner.get_state()}, status=200 if ok else 400)
                return

            if route == "/api/power/cancel":
                state.runner.cancel_power_action()
                self._send_json({"ok": True, "job": state.runner.get_state()})
                return

            if route == "/api/cancel":
                state.runner.cancel()
                self._send_json({"ok": True})
                return

            if route in ("/api/admin/unlock", "/api/macos/sudo-auth"):
                pw = body.get("password", "")
                if OS_KEY == "macos":
                    ok, msg = MAC_SUDO.set_password(pw, verify=True)
                    state.sys_info["macos_sudo_cached"] = MAC_SUDO.is_cached()
                    state.sys_info["needs_gui_admin_unlock"] = not MAC_SUDO.is_cached()
                    if ok:
                        try:
                            scanner = InstalledScanner()
                            state.os_tweaks = get_os_tweaks_catalog(state.sys_info, scanner)
                        except Exception:
                            pass
                    self._send_json(
                        {
                            "ok": ok,
                            "message": msg,
                            "macos_sudo_cached": MAC_SUDO.is_cached(),
                            "needs_gui_admin_unlock": state.sys_info["needs_gui_admin_unlock"],
                            "restarting": False,
                            "os_tweaks": state.os_tweaks,
                        },
                        status=200 if ok else 400,
                    )
                    return

                if OS_KEY == "linux":
                    if os.geteuid() == 0:
                        state.sys_info["needs_gui_admin_unlock"] = False
                        self._send_json({"ok": True, "message": "Already running with root privileges.", "needs_gui_admin_unlock": False, "restarting": False})
                        return
                    if not pw:
                        self._send_json({"ok": False, "error": "Password cannot be empty."}, status=400)
                        return
                    try:
                        p = subprocess.run(
                            ["sudo", "-S", "-v"],
                            input=pw + "\n",
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                            text=True,
                            timeout=15,
                        )
                        if p.returncode != 0:
                            self._send_json({"ok": False, "error": "Incorrect Linux sudo password."}, status=400)
                            return
                    except Exception as exc:
                        self._send_json({"ok": False, "error": f"Failed to verify sudo password: {exc}"}, status=400)
                        return

                    # Password verified! Transparently re-launch this server as root on the exact same port & token
                    self._send_json({
                        "ok": True,
                        "message": "Linux admin privileges unlocked — elevating Control Center...",
                        "needs_gui_admin_unlock": False,
                        "restarting": True,
                    })

                    def _elevate_linux_later(password_str: str):
                        time.sleep(0.35)
                        try:
                            if state.server is not None:
                                state.server.shutdown()
                                state.server.server_close()
                        except Exception:
                            pass
                        preserve = "DISPLAY,WAYLAND_DISPLAY,XAUTHORITY,DBUS_SESSION_BUS_ADDRESS,XDG_CURRENT_DESKTOP,DESKTOP_SESSION,XDG_RUNTIME_DIR"
                        cmd = [
                            "sudo", "-S", f"--preserve-env={preserve}",
                            sys.executable, str(Path(__file__).resolve()),
                            "--no-browser", "--port", str(state.port), "--token", state.token,
                        ]
                        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, cwd=str(REPO_ROOT))
                        if proc.stdin is not None:
                            try:
                                proc.stdin.write((password_str + "\n").encode("utf-8"))
                                proc.stdin.flush()
                                proc.stdin.close()
                            except Exception:
                                pass
                        os._exit(0)

                    threading.Thread(target=_elevate_linux_later, args=(pw,), daemon=True).start()
                    return

                self._send_json({"ok": True, "message": "Already elevated.", "needs_gui_admin_unlock": False, "restarting": False})
                return

            if route == "/api/app/create-desktop-icon":
                ok, msg = create_admin_desktop_shortcut()
                state.sys_info["desktop_icon_exists"] = get_admin_desktop_icon_path().exists()
                self._send_json({"ok": ok, "message": msg, "desktop_icon_exists": state.sys_info["desktop_icon_exists"]}, status=200 if ok else 400)
                return

            if route == "/api/system/sanitize-shared-folder":
                if _block_if_admin_locked("Configuring and sanitizing a shared folder"):
                    return
                target_dir = (body.get("directory") or default_shared_writable_dir()).strip()
                ok, msg = sanitize_shared_folder_immediately(target_dir)
                diff = state.refresh_profile_diff()
                self._send_json({"ok": ok, "message": msg, "directory": target_dir, "profile_diff": diff}, status=200 if ok else 400)
                return

            if route == "/api/update/check":
                info = state.refresh_update_status()
                self._send_json(info)
                return

            if route == "/api/update/apply":
                if state.runner.running:
                    self._send_json({"ok": False, "message": "Cannot self-update while a setup job is running."}, status=409)
                    return
                ok, msg = apply_repo_update()
                if not ok:
                    self._send_json({"ok": False, "message": msg}, status=400)
                    return
                self._send_json({"ok": True, "message": msg, "restarting": True})

                def _restart_later():
                    time.sleep(0.7)
                    cmd = [sys.executable, str(Path(__file__).resolve()), "--no-browser", "--port", str(state.port), "--token", state.token]
                    if OS_KEY == "macos" and MAC_SUDO.is_cached():
                        pf = MAC_SUDO.export_to_temp_file()
                        if pf:
                            cmd.extend(["--mac-askpass-file", pf])
                    try:
                        if state.server is not None:
                            state.server.shutdown()
                            state.server.server_close()
                    except Exception:
                        pass
                    if OS_KEY == "windows":
                        subprocess.Popen(cmd, cwd=str(REPO_ROOT))
                        os._exit(0)
                    else:
                        os.execv(sys.executable, cmd)

                threading.Thread(target=_restart_later, daemon=True).start()
                return

            if route == "/api/users/create":
                if _block_if_admin_locked("Creating a user"):
                    return
                ok, msg = create_user_now(
                    body.get("username", ""),
                    body.get("password", ""),
                    body.get("display_name", ""),
                )
                state.users = list_local_users()
                diff = state.refresh_profile_diff()
                self._send_json({"ok": ok, "message": msg, "users": state.users, "profile_diff": diff}, status=200 if ok else 400)
                return

            if route == "/api/users/set-display-name":
                if _block_if_admin_locked("Renaming a user"):
                    return
                ok, msg = set_user_display_name(body.get("username", ""), body.get("display_name", ""))
                state.users = list_local_users()
                self._send_json({"ok": ok, "message": msg, "users": state.users}, status=200 if ok else 400)
                return

            if route == "/api/users/set-password":
                if _block_if_admin_locked("Changing a password"):
                    return
                ok, msg = set_user_password(body.get("username", ""), body.get("password", ""))
                self._send_json({"ok": ok, "message": msg}, status=200 if ok else 400)
                return

            if route == "/api/users/set-wallpaper":
                if _block_if_admin_locked("Setting wallpaper"):
                    return
                ok, msg = apply_wallpaper_immediately(
                    body.get("username", ""),
                    body.get("wallpaper_path", ""),
                    state.users,
                )
                diff = state.refresh_profile_diff()
                self._send_json({"ok": ok, "message": msg, "profile_diff": diff}, status=200 if ok else 400)
                return

            if route == "/api/users/set-avatar":
                if _block_if_admin_locked("Setting user picture"):
                    return
                ok, msg = apply_avatar_immediately(
                    body.get("username", ""),
                    body.get("avatar_path", ""),
                    state.users,
                )
                if ok:
                    state.users = list_local_users()
                diff = state.refresh_profile_diff()
                self._send_json({"ok": ok, "message": msg, "users": state.users, "profile_diff": diff}, status=200 if ok else 400)
                return

            if route == "/api/users/apply-privacy":
                if _block_if_admin_locked("Applying privacy settings"):
                    return
                ok, msg = apply_user_privacy_immediately(
                    body.get("username", ""),
                    body.get("privacy_options") or [],
                    state.users,
                )
                diff = state.refresh_profile_diff()
                self._send_json({"ok": ok, "message": msg, "profile_diff": diff}, status=200 if ok else 400)
                return

            if route == "/api/upgrade-all":
                if _block_if_admin_locked("Upgrading all apps"):
                    return
                steps = build_upgrade_all_plan()
                ok, msg = state.runner.start_plan(
                    steps,
                    sys_info=state.sys_info,
                    post_action=body.get("post_action"),
                    power_only_on_success=body.get("power_only_on_success"),
                )
                self._send_json({"ok": ok, "message": msg, "job": state.runner.get_state()}, status=200 if ok else 409)
                return

            if route == "/api/users/set-role":
                if _block_if_admin_locked("Changing user role"):
                    return
                ok, msg = set_user_role(body.get("username", ""), bool(body.get("is_admin")), state.users)
                state.users = list_local_users()
                self._send_json({"ok": ok, "message": msg, "users": state.users}, status=200 if ok else 400)
                return

            if route == "/api/users/ssh-key/generate":
                target_u = (body.get("username") or "").strip()
                curr_u = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
                if target_u and target_u != curr_u and _block_if_admin_locked("Generating SSH key for another user"):
                    return
                ok, res = generate_user_ssh_key(target_u, body.get("email", ""), state.users)
                self._send_json(res, status=200 if ok else 400)
                return

            if route == "/api/users/delete":
                if _block_if_admin_locked("Deleting a user"):
                    return
                ok, msg = delete_user_now(body.get("username", ""))
                state.users = list_local_users()
                self._send_json({"ok": ok, "message": msg, "users": state.users}, status=200 if ok else 400)
                return

            self.send_error(404)

    return Handler


def open_browser_safely(url: str) -> None:
    """Open URL in desktop browser (dropping root to SUDO_USER on Linux)."""
    try:
        if OS_KEY == "linux" and os.geteuid() == 0 and os.environ.get("SUDO_USER"):
            sudo_user = os.environ["SUDO_USER"]
            env = os.environ.copy()
            env.setdefault("DISPLAY", ":0")
            subprocess.Popen(
                ["sudo", "-u", sudo_user, "-E", "xdg-open", url],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
            )
            return
        webbrowser.open(url)
    except Exception:
        pass


def pick_free_port(preferred: int) -> int:
    if preferred > 0:
        return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> int:
    parser = argparse.ArgumentParser(description="CrossOS Setup Central Web App")
    parser.add_argument("--port", type=int, default=0, help="Port to bind on 127.0.0.1 (0 = auto)")
    parser.add_argument("--token", type=str, default="", help="Optional session token (used during self-update restart)")
    parser.add_argument("--no-browser", "--cli", dest="no_browser", action="store_true", help="Headless / CLI mode (do not auto-open the web browser)")
    parser.add_argument("--mac-askpass-file", type=str, default="", help="Internal one-time 0600 file for macOS SUDO_ASKPASS")
    args = parser.parse_args()

    if args.mac_askpass_file:
        MAC_SUDO.load_from_file(args.mac_askpass_file)

    if not (APP_DIR / "index.html").exists():
        print(f"Error: Web UI files not found at {APP_DIR}", file=sys.stderr)
        return 1

    print("CrossOS Setup: Scanning system, installed apps, and users...", flush=True)
    token = args.token or secrets.token_urlsafe(24)
    port = pick_free_port(args.port)
    state = CrossOSState(token, port=port)

    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(state))
    state.server = server
    url = f"http://127.0.0.1:{port}/?token={token}"

    print("", flush=True)
    print("============================================================", flush=True)
    print(f"  CrossOS Setup Control Center v{APP_VERSION}", flush=True)
    print(f"  OS: {state.sys_info['os_pretty']} ({state.sys_info['arch']})", flush=True)
    print(f"  Open in browser: {url}", flush=True)
    print("  Press Ctrl+C to stop.", flush=True)
    print("============================================================", flush=True)
    print("", flush=True)

    if not args.no_browser:
        threading.Timer(0.6, open_browser_safely, args=(url,)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down CrossOS Setup...")
        server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
