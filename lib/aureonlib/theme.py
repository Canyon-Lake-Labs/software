# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Theme, accent color, and wallpaper management."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import util

COLOR_DIRS = [Path("/usr/share/color-schemes"), Path.home() / ".local/share/color-schemes"]
WALL_DIRS = [Path("/usr/share/wallpapers"), Path.home() / ".local/share/wallpapers"]

ACCENTS = {
    "Aurora Cyan": (56, 225, 255),
    "Plasma Violet": (139, 92, 246),
    "Aurora Mint": (94, 234, 212),
    "Canyon Gold": (240, 198, 116),
    "Starlight": (248, 250, 252),
    "Lake Blue": (56, 152, 236),
    "Sunset Coral": (240, 113, 120),
}


def schemes() -> list[dict]:
    out = []
    for d in COLOR_DIRS:
        if not d.exists():
            continue
        for p in sorted(d.glob("*.colors")):
            name = p.stem
            for line in util.read(p).splitlines():
                if line.startswith("Name="):
                    name = line.split("=", 1)[1].strip()
                    break
            out.append({"id": p.stem, "name": name, "path": str(p)})
    return out


def wallpapers() -> list[dict]:
    out = []
    for d in WALL_DIRS:
        if not d.exists():
            continue
        for meta in sorted(d.glob("*/metadata.json")):
            try:
                data = json.loads(util.read(meta))
            except ValueError:
                continue
            plugin = data.get("KPlugin", {})
            image = ""
            for cand in sorted((meta.parent / "contents/images").glob("*")):
                if cand.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                    image = str(cand)
                    break
            if not image:
                continue
            out.append({"id": plugin.get("Id", meta.parent.name),
                        "name": plugin.get("Name", meta.parent.name),
                        "description": plugin.get("Description", ""),
                        "path": image})
    # Also accept plain images dropped into the wallpaper folders
    for d in WALL_DIRS:
        if d.exists():
            for img in sorted(d.glob("*.png")):
                if not any(w["path"] == str(img) for w in out):
                    out.append({"id": img.stem, "name": img.stem,
                                "description": "", "path": str(img)})
    return out


def current_scheme() -> str:
    for line in util.read(Path.home() / ".config/kdeglobals").splitlines():
        if line.startswith("ColorScheme="):
            return line.split("=", 1)[1].strip()
    return ""


def apply_scheme(scheme_id: str) -> tuple[int, str]:
    if not util.which("plasma-apply-colorscheme"):
        return 2, "plasma-apply-colorscheme is not available."
    code, out, err = util.run(["plasma-apply-colorscheme", scheme_id], timeout=60)
    return code, (out + err).strip()


def apply_wallpaper(path: str) -> tuple[int, str]:
    if not Path(path).exists():
        return 2, f"Wallpaper not found: {path}"
    if util.which("plasma-apply-wallpaperimage"):
        code, out, err = util.run(["plasma-apply-wallpaperimage", path], timeout=60)
        return code, (out + err).strip()
    # Fallback for minimal Plasma installs
    if util.which("qdbus6"):
        code, out, err = util.run([
            "qdbus6", "org.kde.plasmashell", "/PlasmaShell",
            "org.kde.PlasmaShell.evaluateScript",
            f'desktops().forEach(d => d.wallpaperPlugin="org.kde.image");'
            f'desktops().forEach(d => {{d.currentConfigGroup=["Wallpaper","org.kde.image","General"];'
            f'd.writeConfig("Image","file://{path}");}});'])
        return code, (out + err).strip()
    return 2, "No wallpaper backend is available."


def set_accent(rgb: tuple[int, int, int]) -> tuple[int, str]:
    if not util.which("kwriteconfig6"):
        return 2, "kwriteconfig6 is not available."
    value = ",".join(str(x) for x in rgb)
    code, out, err = util.run(["kwriteconfig6", "--file", "kdeglobals",
                               "--group", "General", "--key", "AccentColor", value], timeout=20)
    if code != 0:
        return code, (out + err).strip()
    # Re-apply the active color scheme so running applications pick it up.
    scheme = current_scheme()
    if scheme:
        apply_scheme(scheme)
    return 0, f"Accent color set to {value}."


def accent_presets() -> dict[str, tuple[int, int, int]]:
    return dict(ACCENTS)


def dark_mode(enable: bool = True) -> tuple[int, str]:
    scheme = "AureonDark" if enable else "AureonLight"
    code, msg = apply_scheme(scheme)
    if code == 0 and util.which("kwriteconfig6"):
        util.run(["kwriteconfig6", "--file", "kdeglobals", "--group", "General",
                  "--key", "ColorScheme", scheme], timeout=20)
        util.run(["kwriteconfig6", "--file", "kdeglobals", "--group", "General",
                  "--key", "EnableDarkMode", "true" if enable else "false"], timeout=20)
    return code, msg
