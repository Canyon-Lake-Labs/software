# Aureon Driver Fetcher

A graphical tool (`aureon-driver-fetcher`, package `aureon-driver-fetcher`) that inspects the
machine and recommends the safe Debian driver/firmware packages for the hardware it actually finds.

- Library: `lib/aureonlib/driverfetch.py`
- App: `applications/driver-fetcher/driver_fetcher.py` (PySide6, icon `aureon-hardware`)
- Tests: `tests/test_driverfetch.py`

## Detection

`detect()` reads `lspci -nnk`, `lsusb`, `/sys/class/net`, `rfkill`, `lsmod`, missing-firmware
lines from `dmesg`, and `/proc/cpuinfo`. `package_state()` adds `dpkg-query` status and
`apt-cache policy` candidates. Each probe records `ok`, `empty` or `unavailable`, so the UI says
"not exposed" instead of guessing when a tool is missing or restricted (`dmesg` is often
root-only).

## Catalog

| Hardware | Packages |
|---|---|
| Intel Wi-Fi | firmware-iwlwifi |
| Realtek Wi-Fi/Ethernet/Bluetooth | firmware-realtek |
| Atheros | firmware-atheros, firmware-ath9k-htc (USB AR9271/AR7010) |
| Broadcom Wi-Fi | firmware-brcm80211; firmware-b43-installer only for b43-only chips (opt-in) |
| MediaTek | firmware-mediatek |
| Ethernet (module-matched) | firmware-bnx2x, -netxen, -qlogic, -cavium, -netronome, -myricom |
| CPU | intel-microcode / amd64-microcode (not recommended in a VM) |
| AMD/Intel/NVIDIA GPU | firmware-amd-graphics, mesa-vulkan-drivers, mesa-utils, vulkan-tools (NVIDIA: firmware-nvidia-graphics) |
| Sound / Bluetooth | firmware-sof-signed, firmware-intel-sound, firmware-intel-misc |

Firmware paths reported missing in `dmesg` are mapped to packages and shown as gaps.

## Safety

- NVIDIA proprietary `nvidia-driver` and `firmware-b43-installer` are **opt-in only**: never
  pre-selected, and `install()` refuses them unless `accept_licenses=True` (the GUI shows the
  license warning in its confirmation dialog). nvidia-driver needs `non-free` enabled, and
  Secure Boot needs DKMS module signing.
- `install()` only accepts names matching the helper's `PKG_RE` **and** present in `CATALOG`.
- Installation runs `/usr/libexec/aureon-helper apt-install <pkgs>` (via sudo -n/pkexec when
  not root) with no shell. Package-list refresh uses the helper's `apt-update`.

## GUI

Hardware and firmware-gap views, a package table with explicit per-package checkboxes (disabled
for installed or unavailable packages), Refresh, Update package lists, Plan details, and
Install selected (disabled when nothing is selected). Scanning and installing run on worker
threads; install output streams live from the real command.

## Limits

- Availability depends on current apt lists; use "Update package lists" first.
- Detection is heuristic, based on PCI/USB IDs and descriptions. Review the plan before installing.
