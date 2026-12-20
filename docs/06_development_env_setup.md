# 06 — CrossOS Python AI Development Environment

With this setup you will be ready for GPU-accelerated AI and Python development on **Windows**, **Linux**, or **macOS**. All tools are industry standards that behave consistently across operating systems.

You can install this entire environment in two ways:
- **Recommended:** Launch the **CrossOS Setup Control Center** ([02 — Control Center Guide](02_control_center_guide.md)) and choose the **`AI / Python Dev`** preset.
- **CLI Only:** Run the standalone scripts (`06x_install_dev_core_setup`, `07x_install_dev_ide`, and `user_dev_install`) directly as documented below.

### Ideal For
- General-purpose Python software development
- Running local LLMs and agentic workflows
- Running AI media models: Text-to-Speech (TTS), Text-to-Video (TTV), Image-to-Video (ITV), Text-to-Audio (TTA), Voice Cloning, etc.

---

## Architecture: Native Python + CUDA / Metal

This setup uses standard native Python (native Windows — no WSL required) with **NVIDIA CUDA** on Windows/Linux and **Apple Metal** on Apple Silicon macOS:

- **C++ Compiler & Build Tools**: Required in the background when Python packages compile native C/C++/CUDA wheels.
- **GPU Compute Libraries**: NVIDIA driver + CUDA Toolkit on Windows/Linux; Apple Metal is built into macOS.
- **Multiple Python Versions (3.8 – 3.14)**: Installed side-by-side so legacy and cutting-edge AI projects can each use their exact required Python version inside virtual environments.
- **Core Dev CLI Tools**: Git (with LF line endings & long paths), Git LFS, Git Xet, GitHub CLI (`gh`), `wget`, `curl`, FFmpeg, eSpeak-NG, and Silver Searcher (`ag`).
- **IDEs & Extensions**: Visual Studio Code and telemetry-free VSCodium, with curated Python/Markdown/TOML/Git/Docker extensions installed per developer user account.
- **Per-User AI Coding CLIs**: **Claude Code (`claude`)**, **OpenCode (`opencode`)**, and **Google Antigravity CLI (`agy`)**, installed per developer account via `user_dev_install` so built-in auto-updates work without admin privileges.

---

## Tools Installed

**x** = Installed by CrossOS Setup · **PI** = Pre-Installed by OS · **n.a.** = Not applicable on this OS

### Script 06 — Development Core Setup (`06x_install_dev_core_setup`)

| Category | Software | macOS | Windows | Linux | License | Notes |
| --- | --- | :---: | :---: | :---: | --- | --- |
| Mode | Developer Mode & Long Paths | PI | x | PI | Free | Enables symlinks for Python venvs and 260+ char paths on Windows |
| Mode | Extended Sleep Settings (8h AC) | x | x | x | Free | Prevents PC from sleeping during long builds or overnight AI runs |
| Compiler | MSVC C++ Build Tools & Win11 SDK | n.a. | x | n.a. | Free, Proprietary | Integrates cleanly with CUDA wheel builds on Windows |
| Compiler | Compiler Tools (`gcc` / `cmake` / headers) | x | n.a. | x | Free, Open Source | macOS: Xcode CLI tools + Homebrew `cmake`; Linux: `build-essential`, `cmake`, `dkms`, headers |
| Driver | NVIDIA GPU Driver | n.a. | x | x | Free, Proprietary | Auto-detected when an NVIDIA GPU is present |
| GPU API | NVIDIA CUDA Toolkit | n.a. | x | x | Free, Proprietary | Apple Silicon uses built-in Metal |
| Python | Python 3.8 & 3.9 | n.a. | x | x | Free, Open Source | Legacy AI model compatibility (Windows/Linux) |
| Python | Python 3.10 | x | x | x | Free, Open Source | Installed side-by-side; global `python`/`python3` shortcut configured |
| Python | Python 3.11 | x | x | x | Free, Open Source | Installed side-by-side |
| Python | Python 3.12 | x | x | x | Free, Open Source | Installed side-by-side |
| Python | Python 3.13 | x | x | x | Free, Open Source | Installed side-by-side |
| Python | Python 3.14 | x | x | x | Free, Open Source | Latest Python release installed side-by-side |
| File Transfer | `wget` | x | x | PI | Free, Open Source | CLI file downloader |
| File Transfer | `curl` | x | PI | x | Free, Open Source | macOS also installs brewed `curl` |
| VCS | Git (LF endings + long paths) | x | x | PI | Free, Open Source | System config enforces LF line endings (`core.autocrlf`) |
| VCS | Git LFS | x | x | x | Free, Open Source | Large File Storage for AI model weights |
| VCS | Git Xet (`git-xet`) | x | x | x | Free, Open Source | Fast chunk-based storage for Hugging Face & large repos |
| VCS | GitHub CLI (`gh`) | x | x | x | Free, Open Source | Official GitHub command-line tool |
| Audio/Video | FFmpeg | x | x | x | Free, Open Source | Used by audio/video/AI pipelines |
| Phonemizer | eSpeak-NG | x | x | x | Free, Open Source | Used by open-source AI TTS models |
| Code Search | Silver Searcher (`ag`) | x | x | x | Free, Open Source | Ultra-fast terminal code search tool |

### Script 07 — Development IDEs (`07x_install_dev_ide`)

| Category | Software | macOS | Windows | Linux | License | Notes |
| --- | --- | :---: | :---: | :---: | --- | --- |
| IDE | Visual Studio Code | x | x | x | Free | Installed system-wide for all users |
| IDE | VSCodium | x | x | x | Free, Open Source | Telemetry-free open-source build of VS Code |

### Per-User Developer Setup (`user_dev_install`)

CrossOS Setup follows a secure admin/user split: system packages are installed once from an **Admin** account, while day-to-day programming runs under a **Standard (non-admin)** user account.

Running `user_dev_install` (either automatically via Step 2/Step 3 of the Control Center when creating/configuring a user, or manually while logged into the developer account) configures `git-xet`, installs per-user AI coding CLIs (so built-in auto-updates work without admin rights), and installs curated extensions for both **VS Code** and **VSCodium**:

| Category | Tool / Extension / Setting | macOS | Windows | Linux | Notes |
| --- | --- | :---: | :---: | :---: | --- |
| Setting | Show File Extensions | *(OS Tweak)* | x | PI | Also configurable system-wide or per-user in the Control Center |
| AI CLI | **Claude Code (`claude`)** | x | x | x | Official per-user native installer (`claude.ai/install.sh` / `install.ps1`) with auto-updates |
| AI CLI | **OpenCode (`opencode`)** | x | x | x | Official per-user installer (`opencode.ai/v2/install` on macOS/Linux; user-scoped WinGet `Anomaly.OpenCode` with GitHub release fallback on Windows) |
| AI CLI | **Google Antigravity CLI (`agy`)** | x | x | x | Official per-user native installer (`antigravity.google/cli/install.sh` / `install.ps1`) with auto-updates |
| IDE Plugin | `ms-python.python` | x | x | x | Python language support & debugging |
| IDE Plugin | `ms-python.vscode-pylance` | x | x | x | Code intelligence & autocomplete (VS Code only) |
| IDE Plugin | `ms-pyright.pyright` | x | x | x | Open-source type checker / autocomplete for VSCodium |
| IDE Plugin | `bierner.markdown-mermaid` | x | x | x | Renders Mermaid diagrams in Markdown preview |
| IDE Plugin | `kevinrose.vsc-python-indent` | x | x | x | Accurate Python auto-indentation |
| IDE Plugin | `tamasfe.even-better-toml` | x | x | x | TOML syntax & schema support (`pyproject.toml`) |
| IDE Plugin | `njpwerner.autodocstring` | x | x | x | Automatic Python docstring generation |
| IDE Plugin | `mhutchie.git-graph` | x | x | x | Visual Git commit graph & branch actions |
| IDE Plugin | `ms-azuretools.vscode-docker` | x | x | x | Manage Dockerfiles, images, and containers |
| IDE Plugin | `pflannery.vscode-versionlens` | x | x | x | Displays latest dependency versions inline |

> **Tip (Control Center extras for developers):** In Step 1 & Step 2 of the Control Center you can also set a **Default Terminal / CMD Starting Folder** (e.g., `C:\dev` or `~/dev`), pin Terminal & VS Code to the Dock/Taskbar, configure each user's **Git `user.name` / `user.email`**, and generate/copy a per-machine **Ed25519 SSH key** for GitHub/GitLab.

---

## Standalone CLI Installation

### Prerequisites
- System prepared as described in [01 — Enable CrossOS Setup](01_enable_crossos_setup.md) (OS updated, package manager ready, repository cloned into the shared folder).
- **Important:** On macOS, run scripts from an admin account **without** prefixing `sudo` (Homebrew forbids running as root; scripts elevate internally when needed and disable interactive Homebrew 6.0+/7.0+ ask prompts automatically).

### TL;DR Summarized Install

**macOS** *(from an admin account):*
```bash
cd /Users/Shared/crossos_setup/mac
./06m_install_dev_core_setup.sh
./07m_install_dev_ide.sh
# Reboot, then from your developer account:
./user_dev_install.sh
```

**Windows** *(from an Administrator terminal):*
```bat
cd C:\shared\crossos_setup\win
06w_install_dev_core_setup.bat
07w_install_dev_ide.bat
:: Reboot, then from your developer account:
user_dev_install.bat
```

**Linux** *(from an admin account):*
```bash
cd /shared/crossos_setup/lin
./06l_install_dev_core_setup.sh
./07l_install_dev_ide.sh
# Reboot, then from your developer account:
./user_dev_install.sh
```

---

## Step-by-Step CLI Walkthrough

Prefer a video walkthrough? Watch: https://youtu.be/XPE14iXlFBQ

### 1. Enter Your OS Directory
| OS | Command |
| --- | --- |
| macOS | `cd /Users/Shared/crossos_setup/mac` |
| Windows | `cd C:\shared\crossos_setup\win` |
| Linux | `cd /shared/crossos_setup/lin` |

### 2. Optional: System Pre-Check
Run the non-destructive checker script to see what is currently present or missing:

| OS | Command |
| --- | --- |
| macOS | `./check06_dev_core_setup.sh` |
| Windows | `check06_dev_core_setup.bat` |
| Linux | `./check06_dev_core_setup.sh` |

Example output:
```text
Running checks...
-------------------
Check file 'Critical:MSVC      '...... ✅ Exists
Check exec 'Critical:Nvidia-smi'...... ✅ Success
Check exec 'Critical:Nvcc-CTK  '...... ❌ Failed
Check exec 'Critical:python3.10'...... ✅ Success
Check exec 'Critical:python3.12'...... ❌ Failed
Check exec 'Critical:git       '...... ✅ Success
Check exec 'Optional:gh-cli    '...... ❌ Failed
Check exec 'Optional:ffmpeg    '...... ❌ Failed
Check exec 'Optional:espeak-ng '...... ❌ Failed
Check exec 'Adviced: VS-Code   '...... ✅ Success
Check exec 'Adviced: VS-Codium '...... ❌ Failed
Check exec 'Adviced: AGsearch  '...... ❌ Failed
```

### 3. Install Core Development Stack
| OS | Command |
| --- | --- |
| macOS | `./06m_install_dev_core_setup.sh` |
| Windows | `06w_install_dev_core_setup.bat` |
| Linux | `./06l_install_dev_core_setup.sh` |

*(Downloads and installs compilers, GPU toolkits, Python versions, and CLI tools — plan ~15–30 minutes depending on connection speed.)*

### 4. Install IDEs
| OS | Command |
| --- | --- |
| macOS | `./07m_install_dev_ide.sh` |
| Windows | `07w_install_dev_ide.bat` |
| Linux | `./07l_install_dev_ide.sh` |

Reboot your system so GPU drivers, PATH updates, and system policies take full effect.

### 5. Configure Developer User Account
Log into your standard developer account (no admin rights needed), navigate back to the OS directory in the shared `crossos_setup` folder, and run:

| OS | Command |
| --- | --- |
| macOS | `./user_dev_install.sh` |
| Windows | `user_dev_install.bat` |
| Linux | `./user_dev_install.sh` |

### 6. Optional: Re-Run System Checker
Re-run `check06_dev_core_setup` to verify all components show `✅ Success`.

---

## Roadmap

- [x] Base cross-OS Python AI development tools (Python 3.8–3.14, CUDA/Metal, Git/LFS/Xet)
- [x] IDE setup & automated per-user extension installation (VS Code & VSCodium)
- [x] Control Center GUI with `AI / Python Dev` preset, Terminal Default Folder & Git/SSH setup
- [ ] Optional virtualization tools suite (QEMU/KVM, Docker Desktop / Podman presets)
