# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Gaming stack detection, profiles, and launcher generation."""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from . import util

HELPER = "/usr/libexec/aureon-helper"
PROFILE_FILE = util.config_path("gaming.json")

DEFAULT_PROFILES = {
    "Balanced": {
        "description": "MangoHud off, GameMode on. The default for everyday play.",
        "env": {"MANGOHUD": "0", "DXVK_HUD": "0"},
        "prefix": ["gamemoderun"],
        "gamescope": False,
    },
    "Performance": {
        "description": "MangoHud overlay, GameMode, DXVK HUD off. Maximum frame pacing.",
        "env": {"MANGOHUD": "1", "MANGOHUD_CONFIG": "fps,frametime,cpu_temp,gpu_temp,gpu_load",
                "DXVK_HUD": "0", "mesa_glthread": "true", "vblank_mode": "0"},
        "prefix": ["gamemoderun"],
        "gamescope": False,
    },
    "Diagnostics": {
        "description": "Verbose DXVK and Vulkan validation hints for troubleshooting.",
        "env": {"MANGOHUD": "1", "DXVK_HUD": "fps,frametimes,devinfo,memory",
                "VKD3D_DEBUG": "warn", "DXVK_LOG_LEVEL": "info"},
        "prefix": ["gamemoderun"],
        "gamescope": False,
    },
}

COMPONENTS = [
    # key, label, kind, identifier, description
    ("steam", "Steam", "apt", "steam-installer", "Valve's store and Proton runtime (non-free)"),
    ("lutris", "Lutris", "apt", "lutris", "Game manager for Wine, emulators, and native titles"),
    ("wine", "Wine", "apt", "wine", "Windows compatibility layer"),
    ("mangohud", "MangoHud", "apt", "mangohud", "Vulkan/OpenGL performance overlay"),
    ("gamemode", "GameMode", "apt", "gamemode", "Feral's on-demand performance daemon"),
    ("goverlay", "GOverlay", "apt", "goverlay", "Graphical MangoHud/vkBasalt configuration"),
    ("vulkan", "Vulkan tools", "apt", "vulkan-tools", "vulkaninfo and diagnostic utilities"),
    ("dxvk", "DXVK", "apt", "dxvk", "Direct3D 9/10/11 to Vulkan translation"),
    ("vkbasalt", "vkBasalt", "apt", "vkbasalt", "Vulkan post-processing layer"),
    ("obs", "OBS Studio", "apt", "obs-studio", "Recording and streaming"),
    ("gamescope", "Gamescope", "apt", "gamescope", "Micro-compositor (not packaged in Debian 13)"),
    ("heroic", "Heroic Games Launcher", "flatpak", "com.heroicgameslauncher.hgl", "Epic, GOG, and Amazon launcher"),
    ("bottles", "Bottles", "flatpak", "com.usebottles.bottles", "Managed Wine prefixes"),
    ("discord", "Discord", "flatpak", "com.discordapp.Discord", "Voice chat (proprietary, via Flathub)"),
]


@dataclass
class Component:
    key: str
    label: str
    kind: str
    identifier: str
    description: str
    installed: bool
    available: bool
    note: str = ""


def _apt_installed(pkg: str) -> bool:
    code, out, _ = util.run(["dpkg-query", "-W", "-f=${Status}", pkg], timeout=10)
    return code == 0 and "install ok installed" in out


_COMPONENTS_CACHE: tuple[float, list[Component]] | None = None


def components(force: bool = False) -> list[Component]:
    global _COMPONENTS_CACHE
    if not force and _COMPONENTS_CACHE and time.time() - _COMPONENTS_CACHE[0] < 30:
        return list(_COMPONENTS_CACHE[1])
    flat_ok = bool(util.which("flatpak"))
    out: list[Component] = []
    for key, label, kind, ident, desc in COMPONENTS:
        if kind == "apt":
            installed = _apt_installed(ident)
            available = bool(util.apt_candidate(ident))
            note = "" if available else "Not available in Debian 13; see the gaming guide."
        else:
            installed = util.is_flatpak_installed(ident)
            available = flat_ok
            note = "" if flat_ok else "Flatpak is not installed."
        out.append(Component(key, label, kind, ident, desc, installed, available, note))
    _COMPONENTS_CACHE = (time.time(), list(out))
    return out


def _load() -> dict:
    data = util.load_json(PROFILE_FILE, None)
    if not isinstance(data, dict) or "profiles" not in data:
        data = {"profiles": DEFAULT_PROFILES, "active": "Balanced"}
        util.save_json(PROFILE_FILE, data)
    for name, prof in DEFAULT_PROFILES.items():
        data["profiles"].setdefault(name, prof)
    return data


def profiles() -> dict:
    return _load()["profiles"]


def active_profile() -> str:
    return _load().get("active", "Balanced")


def set_active(name: str) -> None:
    data = _load()
    if name not in data["profiles"]:
        raise KeyError(name)
    data["active"] = name
    util.save_json(PROFILE_FILE, data)


def save_profile(name: str, profile: dict) -> None:
    data = _load()
    data["profiles"][name] = profile
    util.save_json(PROFILE_FILE, data)


def env_for(name: str | None = None) -> dict[str, str]:
    prof = profiles().get(name or active_profile(), {})
    env = dict(os.environ)
    env.update({k: str(v) for k, v in prof.get("env", {}).items()})
    return env


def command_for(argv: list[str], profile: str | None = None) -> list[str]:
    prof = profiles().get(profile or active_profile(), {})
    prefix = prof.get("prefix", [])
    if prefix and util.which(prefix[0]):
        return [*prefix, *argv]
    return argv


def install_component(key: str) -> tuple[int, str]:
    global _COMPONENTS_CACHE
    for comp in components(force=True):
        if comp.key != key:
            continue
        if comp.installed:
            return 0, f"{comp.label} is already installed."
        if comp.kind == "apt":
            # Steam needs the dedicated path: it enables i386, refreshes APT,
            # and then installs steam-installer. The generic apt-install action
            # bypasses all three steps and fails on a clean live/install system.
            if key == "steam":
                argv = [HELPER, "steam-install"]
            else:
                argv = [HELPER, "apt-install", comp.identifier]
            code, out, err = util.run(util.privileged_command(argv), timeout=3600)
            _COMPONENTS_CACHE = None
            return code, (out + err).strip()
        if comp.kind == "flatpak":
            code, out, err = util.run(
                util.privileged_command([HELPER, "flatpak-install", "flathub", comp.identifier]),
                timeout=3600)
            _COMPONENTS_CACHE = None
            return code, (out + err).strip()
    return 2, f"Unknown component: {key}"


def vulkan_summary() -> str:
    if not util.which("vulkaninfo"):
        return "vulkaninfo is not installed. Install the 'vulkan-tools' package."
    code, out, err = util.run(["vulkaninfo", "--summary"], timeout=40)
    return (out or err).strip()[:12000]


def steam_installed() -> bool:
    # Debian puts the steam launcher in /usr/games, which is not always on a
    # desktop session's PATH. Do not report a successful install as missing.
    return (bool(util.which("steam"))
            or Path("/usr/games/steam").is_file()
            or _apt_installed("steam-installer"))


def proton_versions() -> list[str]:
    found: list[str] = []
    for base in (Path.home() / ".steam/steam/steamapps/common",
                 Path.home() / ".local/share/Steam/steamapps/common"):
        if base.exists():
            found += [p.name for p in base.glob("Proton*") if p.is_dir()]
    return sorted(set(found))


def make_launcher(name: str, command: str, profile: str | None = None) -> Path:
    """Create a real .desktop launcher plus a wrapper that applies the profile."""
    safe = "".join(c if c.isalnum() or c in "-_." else "-" for c in name).strip("-") or "game"
    bindir = Path.home() / ".local/bin"
    appsdir = Path.home() / ".local/share/applications"
    bindir.mkdir(parents=True, exist_ok=True)
    appsdir.mkdir(parents=True, exist_ok=True)
    wrapper = bindir / f"aureon-game-{safe}"
    prof = profiles().get(profile or active_profile(), {})
    lines = ["#!/bin/sh", "# Generated by Aureon Gaming Center", "set -eu"]
    for k, v in prof.get("env", {}).items():
        lines.append(f"export {k}={shlex.quote(str(v))}")
    prefix = " ".join(prof.get("prefix", []))
    cmd = shlex.join(shlex.split(command))
    lines.append(f'exec {prefix + " " if prefix else ""}{cmd} "$@"')
    util.write(wrapper, "\n".join(lines) + "\n", 0o755)
    desktop = f"""[Desktop Entry]
Type=Application
Name={name}
Comment=Launched with the Aureon '{profile or active_profile()}' gaming profile
Exec={wrapper}
Icon=aureon-gaming
Terminal=false
Categories=Game;
"""
    out = appsdir / f"aureon-{safe}.desktop"
    util.write(out, desktop, 0o644)
    return out


def gaming_mode_available() -> tuple[bool, str]:
    if not steam_installed():
        return False, "Steam is not installed."
    if util.which("gamescope"):
        return True, "gamescope -f -W 1920 -H 1080 --steam -bigpicture"
    return True, "steam -bigpicture"


def launch_gaming_mode() -> tuple[int, str]:
    ok, cmd = gaming_mode_available()
    if not ok:
        return 2, cmd
    try:
        subprocess.Popen(shlex.split(cmd), env=env_for())
    except OSError as exc:
        return 1, str(exc)
    return 0, cmd


def status() -> dict:
    comps = components()
    return {
        "steam": steam_installed(),
        "proton": proton_versions(),
        "vulkan": bool(util.which("vulkaninfo")),
        "mangohud": _apt_installed("mangohud"),
        "gamemode": _apt_installed("gamemode"),
        "gamescope": bool(util.which("gamescope")),
        "components": [c.__dict__ for c in comps],
        "active_profile": active_profile(),
    }
