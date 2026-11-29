# Aureon Software — Canyon Lake Labs

<p align="center">
  <img src="icons/apps/aureon-welcome.png" width="96" alt="Aureon">
</p>

<p align="center"><strong>The original application suite for Aureon Linux.</strong><br>
Published by <a href="https://canyonlakelabs.com">Canyon Lake Labs</a>.</p>

---

This repository contains every application Canyon Lake Labs writes for
[Aureon Linux](https://github.com/Canyon-Lake-Labs/Aureon-Linux): Control Center,
Laptop Manager, Hardware Center, Performance Tuner, Network Manager, Backup,
Recovery, System Cleaner, Terminal, Welcome Center, Software Center, System
Manager, Update Center, Gaming Center, Theme Manager, Accounts, Driver Fetcher,
the `aureon` command line, the privileged helper they share, icons, themes,
Debian packaging, and tests. Version 1.3.1-beta2 targets Aureon Delfino.

These are real applications, not mockups. They read live system state, call APT
and Flatpak, write configuration, and run commands through a fixed, audited
privilege boundary.

## Applications

| Application | Command | What it does |
|---|---|---|
| **Accounts** | `aureon-accounts` | Local users through AccountsService/PolicyKit: create, remove, display name, password, administrator role, and opt-in automatic login. |
| **Theme Manager** | `aureon-theme-manager` | Eight Delfino Plasma experiences with KDE as default, previews, dependency checks, apply, restore, reset, import/export, per-user persistence, and optional Xfce 4 / Ubuntu-style GNOME session installation. |
| **Control Center** | `aureon-control-center` | Profile switcher, security/power/disk-encryption status, and a launcher for every Aureon tool. |
| **Laptop Manager** | `aureon-laptop-manager` | Battery health, brightness, keyboard backlight, power profiles, Wi-Fi/Bluetooth radios, thermals, fans, and laptop diagnostics. |
| **Hardware Center** | `aureon-hardware-center` | CPU/GPU/storage/memory inventory, live utilisation, SMART health, Vulkan/OpenGL and driver status. |
| **Driver Fetcher** | `aureon-driver-fetcher` | Detects hardware and firmware gaps, recommends safe Debian driver/firmware packages; NVIDIA proprietary is explicit opt-in. See `docs/driver-fetcher.md`. |
| **Performance Tuner** | `aureon-performance-tuner` | Capability-gated CPU governor, EPP, and power-profile selection with thermals and GPU monitoring; no boot-time tuning. |
| **Network Manager** | `aureon-network-manager` | Wi-Fi scan/connect, interfaces, DNS, NetworkManager restart, and ping diagnostics. |
| **Backup** | `aureon-backup` | User-selected folders to `.tar.zst`; verify and restore. |
| **Recovery** | `aureon-recovery` | System checks, GRUB refresh, initramfs rebuild, package repair, snapshots, boot entries, logs. |
| **System Cleaner** | `aureon-system-cleaner` | Allow-listed cache/trash/APT/journal cleanup only. |
| **Terminal** | `aureon-terminal` | Konsole with the Aureon profile. |
| **Welcome Center** | `aureon-welcome` | First-login orientation, hardware summary, driver detection, recommended software, gaming setup, theme and accent selection, update status, documentation. |
| **Software Center** | `aureon-software` | Searches the real APT index, shows versions, sizes, sections, sources and licenses, installs/removes packages; browses and installs Flatpak apps when Flathub is enabled. |
| **System Manager** | `aureon-system` | Live CPU/RAM, CPU/GPU/storage/network/temperature inventory, service control, startup-app toggles, update status, and guided repairs. |
| **Update Center** | `aureon-updates` / `aureon-update-center` | Checks and installs updates, highlights security updates, reads APT history, lists repositories, verifies package state, documents rollback. |
| **Gaming Center** | `aureon-gaming` | Detects/installs Steam, Lutris, Wine, MangoHud, GameMode, GOverlay, DXVK, vkBasalt, OBS; GPU driver status; Vulkan diagnostics; profiles; launcher generation; Gaming Mode. |
| **CLI** | `aureon` / `aureon-session` | `system`, `hardware`, `update`, `gaming`, `profile`, `drivers`, `doctor`, `repos`, `theme`, `network`, `audio`, `about`; plus `aureon-session list|install` and `aureon-benchmark`. |

## Architecture

```
software/
├── applications/          thirteen PySide6 apps + terminal launcher
├── cli/                   `aureon` and the root-only `aureon-helper`
├── lib/aureonlib/         shared Python library (APT, Flatpak, system, drivers,
│                          gaming, hardware, tuning, backup, cleaner,
│                          recovery, network, themes, Qt widgets)
├── icons/apps/            application icons
├── themes/                optional color-scheme extras
├── debian/                multi-binary Debian source package
├── packages/              package build entry point
├── tests/                 pytest unit, CLI, and headless Qt tests
└── docs/                  developer and user documentation
```

### The privilege boundary

Desktop applications never run `sudo` with arbitrary strings. Every mutating
action goes through `/usr/libexec/aureon-helper`, a small root-only program with
a **fixed action whitelist** (APT install/remove/upgrade/fix, driver install,
Flatpak install/remove/Flathub enable, service start/stop/enable/disable for a
fixed set of units). Package names, Flatpak IDs, and unit names are validated;
no shell is ever invoked. Polkit authenticates the request through
`org.canyonlakelabs.aureon.helper`.

On the live ISO the live account has passwordless sudo, so the helper is reached
through `sudo -n`; the installer deletes that account and rule from the target.

## Install on Aureon

```bash
sudo apt install aureon-tools aureon-welcome aureon-software-center \
     aureon-system-manager aureon-update-manager aureon-gaming-center \
     aureon-control-center aureon-laptop-manager aureon-hardware-center \
     aureon-performance-tuner aureon-network-manager aureon-backup \
     aureon-recovery aureon-system-cleaner aureon-terminal
```

## Build and test

Requirements: Debian 13 (or a Debian 13 container), `debhelper`, `dpkg-dev`,
Python 3.11+, PySide6, `python3-apt`, `python3-psutil`, `pytest`.

```bash
python3 -m pytest -q                      # 26 tests, incl. headless Qt
./packages/build-debs.sh out/             # builds fifteen .deb packages
```

Or use the same container the ISO uses:

```bash
docker build -t aureon-test -f ../Aureon-Linux/build/Dockerfile.builder ../Aureon-Linux/build
docker run --rm -v "$PWD":/software:ro -w /software \
  -e QT_QPA_PLATFORM=offscreen -e HOME=/tmp aureon-test \
  python3 -m pytest -q -p no:cacheprovider
```

## CLI examples

```bash
aureon                       # banner and identity
aureon system                # OS, kernel, CPU, memory, GPU
aureon hardware              # full inventory, storage, network, temperatures
aureon update --check        # list available updates (security highlighted)
aureon update --install      # apply updates through the helper
aureon drivers               # GPU driver status and recommendations
aureon drivers nvidia        # license prompt, then install NVIDIA
aureon gaming status         # component matrix
aureon gaming install steam  # install Steam (adds i386 and accepts non-free)
aureon gaming profile --set Performance
aureon gaming mode           # Steam Big Picture with the active profile
aureon doctor                # health checks with actionable advice
aureon repos                 # APT sources and Flatpak remotes
aureon theme accent "Canyon Gold"
aureon theme experiences
aureon theme 7
```

## Packaging

`debian/` builds fifteen binary packages from one native source package:
`aureon-tools`, `aureon-welcome`, `aureon-software-center`,
`aureon-system-manager`, `aureon-update-manager`, `aureon-gaming-center`,
`aureon-control-center`, `aureon-laptop-manager`, `aureon-hardware-center`,
`aureon-performance-tuner`, `aureon-network-manager`, `aureon-backup`,
`aureon-recovery`, `aureon-system-cleaner`, and `aureon-terminal`.
All are `Architecture: all`; there are no compiled extensions.

## License

Source-available under **The Canyon Lake Labs License, Version 2.0**
(`LicenseRef-CLL-2.0`) — see [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md). It is
**not** an open-source license. Commercial use, AI/ML use, public forks, and
distribution of modified versions are prohibited. Unmodified redistribution is
allowed only under section 3 of the license.

PySide6 (LGPLv3), Qt (LGPLv3), Debian, KDE, and Flatpak components retain their
upstream licenses and are not part of the Work. The Aureon name and logo are
trademarks of Canyon Lake Labs. No proprietary third-party software is
redistributed by this repository.
