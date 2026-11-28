# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Safe diagnostics and repair actions for Aureon Recovery."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import util

HELPER = "/usr/libexec/aureon-helper"


@dataclass
class Check:
    key: str
    label: str
    status: str  # ok | warn | error | info
    detail: str


def _boot_mode() -> str:
    return "UEFI" if Path("/sys/firmware/efi").exists() else "BIOS/Legacy"


def checks() -> list[Check]:
    out: list[Check] = []
    out.append(Check("boot", "Boot mode", "info", _boot_mode()))
    root = util.run(["findmnt", "-n", "-o", "FSTYPE,SOURCE", "/"], timeout=10)
    if root[0] == 0:
        out.append(Check("root", "Root filesystem", "ok", root[1].strip()))
    else:
        out.append(Check("root", "Root filesystem", "warn", "findmnt unavailable"))
    code, out_df, _ = util.run(["df", "-h", "/", "/boot", "/boot/efi"], timeout=10)
    out.append(Check("space", "Disk space", "ok" if code == 0 else "warn", out_df.strip()))
    code, failed, _ = util.run(["systemctl", "--failed", "--no-legend", "--no-pager"], timeout=15)
    out.append(Check("services", "Failed services", "ok" if not failed.strip() else "warn",
                     failed.strip() or "None"))
    code, audit, _ = util.run(["dpkg", "--audit"], timeout=20)
    out.append(Check("packages", "Package database", "ok" if not audit.strip() else "warn",
                     audit.strip() or "No broken packages"))
    code, kerr, _ = util.run(["journalctl", "-k", "-p", "err", "-n", "12", "--no-pager"], timeout=20)
    out.append(Check("kernel", "Recent kernel errors", "warn" if kerr.strip() else "ok",
                     kerr.strip() or "No recent kernel errors"))
    if util.which("snapper"):
        code, snaps, _ = util.run(["snapper", "--config", "root", "list"], timeout=20)
        if code == 0:
            out.append(Check("snapshots", "Snapshots", "info", snaps.strip()[:2000]))
    return out


def snapshots() -> str:
    if not util.which("snapper"):
        return "Snapper is not installed. Btrfs snapshots are optional."
    code, out, err = util.run(["snapper", "--config", "root", "list"], timeout=20)
    return (out + err).strip() if code == 0 else (err or "No root snapper configuration.")


def repair_grub() -> tuple[int, str]:
    code, out, err = util.run(util.privileged_command([HELPER, "grub-refresh"]), timeout=300)
    return code, (out + err).strip()


def rebuild_initramfs() -> tuple[int, str]:
    code, out, err = util.run(util.privileged_command([HELPER, "initramfs-rebuild"]), timeout=900)
    return code, (out + err).strip()


def repair_packages() -> tuple[int, str]:
    log = []
    for action in ("dpkg-configure", "apt-fix"):
        code, out, err = util.run(util.privileged_command([HELPER, action]), timeout=900)
        log.append((out + err).strip())
        if code != 0:
            return code, "\n".join(log)
    return 0, "\n".join(log)


def restart_network() -> tuple[int, str]:
    code, out, err = util.run(util.privileged_command(
        [HELPER, "service-restart", "NetworkManager"]), timeout=90)
    return code, (out + err).strip()


def boot_entries() -> str:
    if not util.which("efibootmgr") or not Path("/sys/firmware/efi").exists():
        return "Legacy BIOS boot. GRUB is installed in the disk MBR."
    code, out, err = util.run(["efibootmgr", "-v"], timeout=15)
    return (out + err).strip()


def logs() -> str:
    code, out, err = util.run(["journalctl", "-p", "warning", "-n", "300", "--no-pager"], timeout=30)
    return (out + err).strip()
