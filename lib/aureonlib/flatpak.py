# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Flatpak integration (optional; Flathub is never enabled silently)."""
from __future__ import annotations

from . import util

HELPER = "/usr/libexec/aureon-helper"


def available() -> bool:
    return bool(util.which("flatpak"))


def remotes() -> list[dict]:
    if not available():
        return []
    code, out, _ = util.run(["flatpak", "remotes", "--columns=name,url,options"], timeout=20)
    result = []
    if code == 0:
        for line in out.splitlines():
            parts = line.split("\t")
            if parts and parts[0]:
                result.append({"name": parts[0],
                               "url": parts[1] if len(parts) > 1 else "",
                               "options": parts[2] if len(parts) > 2 else ""})
    return result


def has_remote(name: str = "flathub") -> bool:
    return any(r["name"] == name for r in remotes())


def installed() -> list[dict]:
    if not available():
        return []
    code, out, _ = util.run(
        ["flatpak", "list", "--app", "--columns=application,name,version,origin"], timeout=30)
    result = []
    if code == 0:
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) >= 2:
                result.append({"id": parts[0], "name": parts[1],
                               "version": parts[2] if len(parts) > 2 else "",
                               "origin": parts[3] if len(parts) > 3 else ""})
    return result


def search(query: str, limit: int = 40) -> list[dict]:
    if not available() or not has_remote():
        return []
    code, out, err = util.run(
        ["flatpak", "search", "--columns=application,name,description,version", query],
        timeout=60)
    result = []
    if code == 0:
        for line in out.splitlines()[:limit]:
            parts = line.split("\t")
            if len(parts) >= 2:
                result.append({"id": parts[0], "name": parts[1],
                               "description": parts[2] if len(parts) > 2 else "",
                               "version": parts[3] if len(parts) > 3 else ""})
    return result


def install(app_id: str, remote: str = "flathub") -> tuple[int, str]:
    if not has_remote(remote):
        return 2, f"Flatpak remote '{remote}' is not configured."
    code, out, err = util.run(
        util.privileged_command([HELPER, "flatpak-install", remote, app_id]), timeout=3600)
    return code, (out + err).strip()


def remove(app_id: str) -> tuple[int, str]:
    code, out, err = util.run(
        util.privileged_command([HELPER, "flatpak-remove", app_id]), timeout=1200)
    return code, (out + err).strip()


def add_flathub() -> tuple[int, str]:
    code, out, err = util.run(
        util.privileged_command([HELPER, "flatpak-add-flathub"]), timeout=600)
    return code, (out + err).strip()


def app_installed(app_id: str) -> bool:
    return any(a["id"] == app_id for a in installed())
