# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Optional desktop sessions installed on demand.

KDE Plasma is the default and is never removed. Xfce 4 and an Ubuntu-style
GNOME session are separate package sets. Installing one only makes its session
available in SDDM; it does not restart or replace the running desktop.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import util

HELPER = "/usr/libexec/aureon-helper"


@dataclass(frozen=True)
class SessionSpec:
    key: str
    name: str
    description: str
    marker: str
    packages: tuple[str, ...]


SESSIONS: tuple[SessionSpec, ...] = (
    SessionSpec(
        "xfce",
        "Xfce 4",
        "Classic, lightweight Xfce 4 desktop with Thunar, a conventional panel, "
        "and the Xfce settings daemons. Useful on older hardware and small VMs.",
        "xfce4-session",
        ("xfce4", "xfce4-goodies", "xfce4-session", "xfce4-terminal",
         "xfce4-settings", "thunar", "yaru-theme-gtk", "yaru-theme-icon"),
    ),
    SessionSpec(
        "ubuntu",
        "Ubuntu-style GNOME",
        "GNOME Shell with Ubuntu's Yaru colour, icon, shell and sound themes, "
        "plus the Ubuntu Dock extension. An Aureon layout and wallpaper are "
        "applied at login; Canonical does not endorse Aureon.",
        "gnome-shell",
        ("gnome-shell", "gnome-session", "gnome-terminal", "nautilus",
         "gnome-control-center", "gnome-tweaks", "gnome-shell-ubuntu-extensions",
         "gnome-shell-extension-ubuntu-dock", "yaru-theme-gtk", "yaru-theme-icon", "yaru-theme-gnome-shell",
         "yaru-theme-sound", "ubuntu-wallpapers"),
    ),
)


def get(key: str) -> SessionSpec:
    for spec in SESSIONS:
        if spec.key == key:
            return spec
    raise KeyError(key)


def _installed(package: str) -> bool:
    code, out, _ = util.run(["dpkg-query", "-W", "-f=${Status}", package], timeout=10)
    return code == 0 and "install ok installed" in out


def installed(key: str) -> bool:
    try:
        return _installed(get(key).marker)
    except KeyError:
        return False


def available(key: str) -> bool:
    try:
        spec = get(key)
    except KeyError:
        return False
    return bool(util.apt_candidate(spec.marker))


def install(key: str) -> tuple[int, str]:
    """Install a fixed session package set through the privileged helper.

    The helper accepts only ``xfce`` and ``ubuntu`` and owns the package list.
    The GUI must ask the user to log out after this returns success.
    """
    try:
        spec = get(key)
    except KeyError:
        return 2, f"Unknown desktop session: {key}"
    if installed(key):
        return 0, f"{spec.name} is already installed. Log out and choose it in SDDM."
    if not available(key):
        return 2, (f"{spec.name} is not available in the configured Debian repositories. "
                  "Connect to the network and refresh APT first.")
    code, out, err = util.run(
        util.privileged_command([HELPER, "desktop-session-install", key]), timeout=3600)
    return code, (out + err).strip()


def status() -> list[dict]:
    return [{
        "key": spec.key,
        "name": spec.name,
        "description": spec.description,
        "installed": installed(spec.key),
        "available": available(spec.key),
        "packages": list(spec.packages),
    } for spec in SESSIONS]
