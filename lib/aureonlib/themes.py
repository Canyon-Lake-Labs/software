# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Delfino desktop-experience themes: discovery, validation, apply, restore.

A theme package is a directory with a ``theme.json`` (schema 1) plus colour
schemes, a Plasma style, sounds, wallpapers, previews and a Plasma layout
script. The catalog ships in /usr/share/aureon/themes; users can import more
into ~/.local/share/aureon/themes. Applying a theme only uses supported KDE
tools (plasma-apply-*, kwriteconfig6) and the plasmashell scripting DBus API,
all invoked with argument lists - never through a shell.

The older ``theme`` module (accent colours, loose schemes) is unchanged.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import tempfile
import time
import zipfile
from datetime import date
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from . import util

SCHEMA = 1
FAMILIES = ("windows", "ubuntu", "native")
RESOURCE_LEVELS = ("low", "medium", "high")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
KEY_RE = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
CONFIG_FILES = ("kdeglobals", "kwinrc", "plasmarc", "kcminputrc")
UNSET = "__aureon_unset__"
APPLETSRC = "plasma-org.kde.plasma.desktop-appletsrc"
MAX_IMPORT_FILES = 600
MAX_IMPORT_BYTES = 80 * 1024 * 1024
IMPORT_EXTS = {".json", ".js", ".colors", ".svg", ".png", ".jpg", ".jpeg", ".wav",
               ".ogg", ".theme", ".md", ".txt", ".desktop", ".qml", ".webp"}
IMPORT_NAMES = {"colors"}  # extensionless Plasma desktoptheme colour file
VERIFICATION_STATES = ("live-tested", "partial", "untested")
VERIFICATION_KEYS = ("status", "tested_on", "environment", "notes", "variants")
VERIFICATION_LABELS = {"live-tested": "LIVE-TESTED", "partial": "PARTIALLY TESTED",
                       "untested": "NOT LIVE-TESTED"}
KEEP_SNAPSHOTS = 10
THEME_SOURCE_ENV = "AUREON_THEME_PATH"


# ---- locations (evaluated lazily so tests can redirect HOME) ---------------

def _home() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def _data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or _home() / ".local/share")


def _config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or _home() / ".config")


def system_dirs() -> list[Path]:
    dirs = [Path(p) for p in os.environ.get(THEME_SOURCE_ENV, "").split(":") if p]
    return dirs + [Path("/usr/share/aureon/themes")]


def user_dir() -> Path:
    return _data_home() / "aureon/themes"


def selection_file() -> Path:
    return _config_home() / "aureon/theme.json"


def state_dir() -> Path:
    return _data_home() / "aureon/theme-state"


def _run(cmd: list[str], timeout: int = 60):
    return util.run(cmd, timeout=timeout)


class ThemeError(Exception):
    """A user-presentable failure (bad package, missing tool, ...)."""


# ---- validation -------------------------------------------------------------

def _safe_rel(rel) -> bool:
    if not isinstance(rel, str) or not rel or "\x00" in rel:
        return False
    p = Path(rel)
    return not p.is_absolute() and ".." not in p.parts


def _need(errors, cond, msg):
    if not cond:
        errors.append(msg)
    return cond


def _validate_verification(errors: list[str], ver, variants) -> None:
    """Strictly check the optional ``verification`` object (absent = untested)."""
    if not _need(errors, isinstance(ver, dict), "verification must be an object"):
        return
    for key in ver:
        _need(errors, key in VERIFICATION_KEYS, f"verification.{key} is not a known field")
    status = ver.get("status")
    if not _need(errors, status in VERIFICATION_STATES,
                 f"verification.status must be one of {VERIFICATION_STATES}"):
        return
    text = lambda v, n: isinstance(v, str) and 0 < len(v.strip()) <= n and not re.search(r"[\x00-\x1f]", v)
    if status != "untested":
        on = ver.get("tested_on")
        valid = isinstance(on, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", on) is not None
        if valid:
            try:
                valid = date.fromisoformat(on) <= date.today()
            except ValueError:
                valid = False
        _need(errors, valid, "verification.tested_on must be a real YYYY-MM-DD date, not in the future")
        _need(errors, text(ver.get("environment"), 200),
              "verification.environment is required (max 200 characters)")
    for key, limit in (("environment", 200), ("notes", 1000)):
        if key in ver:
            _need(errors, text(ver[key], limit), f"verification.{key} must be 1-{limit} printable characters")
    if "tested_on" in ver and status == "untested":
        errors.append("verification.tested_on is only allowed for live-tested or partial")
    if "variants" in ver:
        names = ver["variants"]
        ok = isinstance(names, list) and names and all(isinstance(n, str) for n in names) \
            and len(set(names)) == len(names)
        if _need(errors, ok, "verification.variants must be a non-empty list of unique variant ids"):
            known = variants if isinstance(variants, dict) else {}
            _need(errors, all(n in known for n in names), "verification.variants names an unknown variant")


def validate_manifest(data: dict, root: Path | None = None) -> list[str]:
    """Return a list of schema problems (empty when the package is valid)."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["theme.json must contain an object"]
    _need(errors, data.get("schema") == SCHEMA, f"schema must be {SCHEMA}")
    tid = data.get("id")
    _need(errors, isinstance(tid, str) and ID_RE.match(tid or ""), "id must match [a-z0-9-]{1,40}")
    for key in ("name", "description", "version", "author", "license"):
        _need(errors, isinstance(data.get(key), str) and data.get(key), f"{key} is required")
    _need(errors, data.get("family") in FAMILIES, f"family must be one of {FAMILIES}")
    _need(errors, data.get("resource_level") in RESOURCE_LEVELS,
          f"resource_level must be one of {RESOURCE_LEVELS}")
    variants = data.get("variants")
    if _need(errors, isinstance(variants, dict) and variants, "variants must be a non-empty object"):
        _need(errors, data.get("default_variant") in variants, "default_variant must name a variant")
        for vid, v in variants.items():
            _need(errors, bool(NAME_RE.match(str(vid))), f"variant id {vid!r} is invalid")
            if not isinstance(v, dict):
                errors.append(f"variant {vid} must be an object")
                continue
            for key in ("name", "color_scheme", "plasma_style"):
                _need(errors, isinstance(v.get(key), str) and NAME_RE.match(v.get(key) or "") or
                      (key == "name" and isinstance(v.get(key), str) and v.get(key)),
                      f"variant {vid}.{key} is invalid")
            for key in ("color_scheme_file", "plasma_style_dir", "wallpaper", "preview"):
                rel = v.get(key)
                if not _need(errors, _safe_rel(rel), f"variant {vid}.{key} must be a safe relative path"):
                    continue
                if root is not None:
                    _need(errors, (root / rel).exists(), f"variant {vid}.{key}: {rel} does not exist")
    requires = data.get("requires")
    if _need(errors, isinstance(requires, dict), "requires must be an object"):
        for key in ("tools", "plasmoids"):
            _need(errors, isinstance(requires.get(key), list), f"requires.{key} must be a list")
        for item in requires.get("tools", []) if isinstance(requires.get("tools"), list) else []:
            group = item if isinstance(item, list) else [item]
            _need(errors, all(isinstance(t, str) and NAME_RE.match(t) for t in group),
                  f"requires.tools entry {item!r} is invalid")
    app = data.get("appearance")
    if _need(errors, isinstance(app, dict), "appearance must be an object"):
        _need(errors, isinstance(app.get("icons"), list) and app.get("icons"),
              "appearance.icons must be a non-empty list")
        cur = app.get("cursor") or {}
        _need(errors, isinstance(cur.get("candidates"), list) and cur.get("candidates"),
              "appearance.cursor.candidates must be a non-empty list")
        for name in list(app.get("icons") or []) + list(cur.get("candidates") or []):
            _need(errors, isinstance(name, str) and NAME_RE.match(name), f"theme name {name!r} is invalid")
        snd = app.get("sounds")
        if snd is not None:
            _need(errors, isinstance(snd, dict) and NAME_RE.match(str(snd.get("theme", ""))) and
                  _safe_rel(snd.get("dir")), "appearance.sounds needs a valid theme and dir")
            if root is not None and isinstance(snd, dict) and _safe_rel(snd.get("dir")):
                _need(errors, (root / snd["dir"] / "index.theme").exists(), "sounds/index.theme missing")
    layout = data.get("layout")
    if _need(errors, isinstance(layout, dict), "layout must be an object"):
        script = layout.get("script")
        if _need(errors, _safe_rel(script), "layout.script must be a safe relative path") and root is not None:
            _need(errors, (root / script).is_file(), f"layout script {script} does not exist")
    for i, entry in enumerate((data.get("behavior") or {}).get("config", [])):
        ok = (isinstance(entry, dict) and entry.get("file") in CONFIG_FILES
              and KEY_RE.match(str(entry.get("group", ""))) and KEY_RE.match(str(entry.get("key", "")))
              and isinstance(entry.get("value"), str) and not re.search(r"[\x00-\x1f]", entry["value"]))
        _need(errors, ok, f"behavior.config[{i}] is not an allowed setting")
    if "verification" in data:
        _validate_verification(errors, data["verification"], variants)
    return errors


def validate_dir(path) -> list[str]:
    path = Path(path)
    manifest = path / "theme.json"
    if not manifest.is_file():
        return ["theme.json is missing"]
    try:
        data = json.loads(manifest.read_text())
    except (OSError, ValueError) as exc:
        return [f"theme.json is unreadable: {exc}"]
    return validate_manifest(data, path)


# ---- discovery & dependencies ----------------------------------------------

@dataclass
class Theme:
    data: dict
    path: Path
    source: str  # "system" | "user"

    @property
    def id(self) -> str:
        return self.data["id"]

    @property
    def name(self) -> str:
        return self.data["name"]

    @property
    def variants(self) -> dict:
        return self.data["variants"]

    def variant_id(self, variant: str | None) -> str:
        vid = variant or self.data["default_variant"]
        if vid not in self.variants:
            raise ThemeError(f"{self.name} has no variant '{vid}'.")
        return vid

    def preview(self, variant: str | None = None) -> Path:
        return self.path / self.variants[self.variant_id(variant)]["preview"]

    @property
    def verification(self) -> dict:
        return verification(self)


def verification(theme: "Theme | dict") -> dict:
    """Normalised verification status: state, label, date, environment, notes, variants.

    A missing block means ``untested``. Only the shipped catalog (source ``system``) may
    claim testing; a user-imported theme's self-reported claim is kept as ``claimed`` but
    never displayed as verified. Presence of assets or previews never implies testing.
    """
    data = theme.data if isinstance(theme, Theme) else theme
    source = theme.source if isinstance(theme, Theme) else "system"
    raw = data.get("verification") if isinstance(data, dict) else None
    ok = isinstance(raw, dict) and not _validation_errors_of(raw, data)
    claimed = raw["status"] if ok else "untested"
    state = claimed if source == "system" else "untested"
    out = {"state": state, "label": VERIFICATION_LABELS[state], "claimed": claimed,
           "date": "", "environment": "", "notes": "", "variants": []}
    if ok and state != "untested":
        out.update(date=raw.get("tested_on", ""), environment=raw.get("environment", ""),
                   notes=raw.get("notes", ""), variants=list(raw.get("variants", [])))
    elif ok and source != "system":
        out["notes"] = "Imported theme: its self-reported verification is not trusted."
    elif ok:
        out["notes"] = raw.get("notes", "")
    return out


def _validation_errors_of(raw: dict, data: dict) -> list[str]:
    errors: list[str] = []
    _validate_verification(errors, raw, data.get("variants"))
    return errors


def verification_summary(items: "list[Theme] | None" = None) -> dict:
    """Counts of live-tested / partial / untested themes plus per-theme ids."""
    items = discover() if items is None else items
    out = {"total": len(items), "live-tested": 0, "partial": 0, "untested": 0,
           "ids": {"live-tested": [], "partial": [], "untested": []}}
    for t in items:
        state = verification(t)["state"]
        out[state] += 1
        out["ids"][state].append(t.id)
    return out


def discover(include_invalid: bool = False) -> list[Theme]:
    """All valid themes, sorted by catalog order. User themes never shadow system ones."""
    found: dict[str, Theme] = {}
    sources = [(d, "system") for d in system_dirs()] + [(user_dir(), "user")]
    for base, source in sources:
        if not base.is_dir():
            continue
        for sub in sorted(base.iterdir()):
            if not (sub / "theme.json").is_file():
                continue
            try:
                data = json.loads((sub / "theme.json").read_text())
            except (OSError, ValueError):
                continue
            if validate_manifest(data, sub):
                continue
            if data["id"] in found or data["id"] != sub.name:
                continue
            found[data["id"]] = Theme(data, sub, source)
    return sorted(found.values(), key=lambda t: (t.data.get("order", 999), t.id))


def get(theme_id: str) -> Theme:
    for t in discover():
        if t.id == theme_id:
            return t
    raise ThemeError(f"Theme '{theme_id}' was not found or failed validation.")


def default_theme() -> Theme:
    themes = discover()
    for t in themes:
        if t.data.get("default"):
            return t
    if themes:
        return themes[0]
    raise ThemeError("No Delfino themes are installed (package aureon-themes).")


def grouped() -> dict[str, list[Theme]]:
    out: dict[str, list[Theme]] = {f: [] for f in FAMILIES}
    for t in discover():
        out[t.data["family"]].append(t)
    return out


def _plasmoid_present(plugin_id: str) -> bool:
    roots = [Path("/usr/share/plasma/plasmoids"), _data_home() / "plasma/plasmoids"]
    if any((r / plugin_id).is_dir() for r in roots):
        return True
    for lib in Path("/usr/lib").glob("*/qt6/plugins/plasma/applets"):
        if (lib / f"{plugin_id}.so").exists():
            return True
    return (Path("/usr/lib/qt6/plugins/plasma/applets") / f"{plugin_id}.so").exists()


def _find_tool(name: str) -> str | None:
    found = util.which(name)
    if found:
        return found
    for base in ("/usr/lib/x86_64-linux-gnu/libexec", "/usr/lib/aarch64-linux-gnu/libexec",
                 "/usr/libexec", "/usr/lib/libexec"):
        cand = Path(base) / name
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand)
    return None


def _installed_names(kind: str) -> set[str]:
    """Installed icon/cursor themes. kind: 'icons' or 'cursors'."""
    names = set()
    for base in (Path("/usr/share/icons"), _data_home() / "icons", _home() / ".icons"):
        if not base.is_dir():
            continue
        for sub in base.iterdir():
            if kind == "cursors" and (sub / "cursors").is_dir():
                names.add(sub.name)
            elif kind == "icons" and (sub / "index.theme").is_file():
                names.add(sub.name)
    return names


def installed_icon_themes() -> list[str]:
    return sorted(_installed_names("icons"))


def installed_cursor_themes() -> list[str]:
    return sorted(_installed_names("cursors"))


def installed_plasma_styles() -> list[str]:
    out = set()
    for base in (Path("/usr/share/plasma/desktoptheme"), _data_home() / "plasma/desktoptheme"):
        if base.is_dir():
            out.update(p.name for p in base.iterdir() if (p / "metadata.json").is_file())
    return sorted(out)


def _style_base(theme: Theme) -> str:
    base = theme.data.get("appearance", {}).get("plasma_style_base", "breeze")
    return "breeze" if base == "breeze-light" else base


def _base_style_dir(theme: Theme) -> Path | None:
    """Find the installed Breeze style used as the complete artwork base."""
    base = _style_base(theme)
    for root in (Path("/usr/share/plasma/desktoptheme"),):
        candidate = root / base
        if candidate.is_dir() and (candidate / "widgets").is_dir():
            return candidate
    return None


def _plasma_style(theme: Theme, variant: dict) -> str:
    """Use the installed generated style when it has complete widget artwork."""
    style = variant["plasma_style"]
    style_dir = _data_home() / "plasma/desktoptheme" / style
    if (style_dir / "widgets").is_dir() or (style_dir / "dialogs").is_dir():
        return style
    base = _style_base(theme)
    installed = installed_plasma_styles()
    if base in installed:
        return base
    return "breeze" if "breeze" in installed else style


def installed_sound_themes() -> list[str]:
    out = set()
    for base in (Path("/usr/share/sounds"), _data_home() / "sounds"):
        if base.is_dir():
            out.update(p.name for p in base.iterdir() if (p / "index.theme").is_file())
    return sorted(out)


def installed_wallpapers() -> list[dict]:
    out = []
    for base in (_data_home() / "aureon/wallpapers", Path("/usr/share/wallpapers")):
        if base.is_dir():
            for img in sorted(base.rglob("*")):
                if img.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".svg") and img.is_file():
                    out.append({"name": img.stem, "path": str(img)})
    return out


def dependencies(theme: Theme) -> dict:
    """Report tool/plasmoid/asset availability. Never raises."""
    req = theme.data["requires"]
    missing_tools, tools = [], {}
    for item in req.get("tools", []):
        group = item if isinstance(item, list) else [item]
        hit = next((g for g in group if _find_tool(g)), None)
        label = " | ".join(group)
        tools[label] = hit
        if not hit:
            missing_tools.append(label)
    missing_plasmoids = [p for p in req.get("plasmoids", []) if not _plasmoid_present(p)]
    optional_missing = [p for p in req.get("optional_plasmoids", []) if not _plasmoid_present(p)]
    optional_missing += [t for t in req.get("optional_tools", []) if not _find_tool(t)]
    app = theme.data["appearance"]
    icons_ok = any(n in installed_icon_themes() for n in app["icons"])
    cursors_ok = any(n in installed_cursor_themes() for n in app["cursor"]["candidates"])
    notes = []
    if not icons_ok:
        notes.append("None of the preferred icon themes (" + ", ".join(app["icons"]) +
                     ") is installed; the current icon theme is kept.")
    if not cursors_ok:
        notes.append("None of the preferred cursor themes (" + ", ".join(app["cursor"]["candidates"]) +
                     ") is installed; the current cursor theme is kept.")
    ok = not missing_tools and not missing_plasmoids
    return {"ok": ok, "missing_tools": missing_tools, "missing_plasmoids": missing_plasmoids,
            "optional_missing": optional_missing, "icons_available": icons_ok,
            "cursors_available": cursors_ok, "tools": tools, "notes": notes,
            "state": "ready" if ok and not notes else ("degraded" if ok else "missing")}


def session_type() -> str:
    kind = os.environ.get("XDG_SESSION_TYPE", "").lower()
    if kind in ("wayland", "x11"):
        return kind
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    return "x11" if os.environ.get("DISPLAY") else "none"


# ---- results ----------------------------------------------------------------

@dataclass
class Result:
    ok: bool = True
    steps: list[dict] = field(default_factory=list)
    message: str = ""

    def text(self) -> str:
        lines = []
        for s in self.steps:
            mark = {"ok": "OK  ", "warn": "WARN", "fail": "FAIL", "skip": "SKIP"}[s["status"]]
            lines.append(f"[{mark}] {s['name']}")
            if s["output"]:
                lines.append("       " + s["output"].replace("\n", "\n       "))
        if self.message:
            lines.append(self.message)
        return "\n".join(lines)


class _Runner:
    """Records each step with its real command output."""

    def __init__(self, log=None):
        self.result = Result()
        self.log = log or (lambda line: None)

    def step(self, name: str, cmd: list[str] | None, required: bool = True,
             timeout: int = 60, ok_codes=(0,)) -> bool:
        if cmd is None:
            return self.add(name, "skip", "")
        code, out, err = _run(cmd, timeout=timeout)
        text = (out + err).strip()
        if code in ok_codes:
            return self.add(name, "ok", text)
        return self.add(name, "fail" if required else "warn", text or f"exit status {code}")

    def add(self, name: str, status: str, output: str) -> bool:
        self.result.steps.append({"name": name, "status": status, "output": output})
        self.log(f"[{status}] {name}" + (f": {output}" if output else ""))
        if status == "fail":
            self.result.ok = False
        return status in ("ok", "skip")


# ---- KDE config helpers -----------------------------------------------------

def _read_key(file: str, group: str, key: str) -> str | None:
    tool = _find_tool("kreadconfig6")
    if not tool:
        raise ThemeError("kreadconfig6 (kf6-kconfig) is not installed.")
    code, out, _ = _run([tool, "--file", file, "--group", group, "--key", key, "--default", UNSET], 20)
    if code != 0:
        raise ThemeError(f"kreadconfig6 failed for {file}/{group}/{key}.")
    val = out.rstrip("\n")
    return None if val == UNSET else val


def _write_key(file: str, group: str, key: str, value: str | None) -> tuple[int, str]:
    tool = _find_tool("kwriteconfig6")
    if not tool:
        return 127, "kwriteconfig6 (kf6-kconfig) is not installed."
    cmd = [tool, "--file", file, "--group", group, "--key", key]
    cmd += ["--delete"] if value is None else [value]
    code, out, err = _run(cmd, 20)
    return code, (out + err).strip()


def _qdbus() -> str | None:
    for name in ("qdbus6", "qdbus-qt6", "qdbus"):
        found = _find_tool(name)
        if found:
            return found
    return None


def plasmashell_running() -> bool:
    qdbus = _qdbus()
    if not qdbus:
        return False
    code, _, _ = _run([qdbus, "org.kde.plasmashell", "/PlasmaShell"], 10)
    return code == 0


def _notify_all(runner: _Runner) -> None:
    qdbus = _qdbus()
    if not qdbus:
        runner.add("Notify running applications", "warn", "qdbus is not installed; running applications may need a restart.")
        return
    runner.step("Notify KWin of new settings", [qdbus, "org.kde.KWin", "/KWin", "reconfigure"],
                required=False, timeout=20)
    runner.step("Notify applications of style change",
                [qdbus, "org.kde.KGlobalSettings", "/KGlobalSettings",
                 "org.kde.KGlobalSettings.notifyChange", "2", "0"], required=False, timeout=20)


def _tracked_keys(theme: Theme | None) -> list[tuple[str, str, str]]:
    keys = [("kdeglobals", "General", "ColorScheme"), ("kdeglobals", "Icons", "Theme"),
            ("kdeglobals", "Sounds", "Theme"), ("kdeglobals", "KDE", "LookAndFeelPackage"),
            ("kcminputrc", "Mouse", "cursorTheme"), ("kcminputrc", "Mouse", "cursorSize"),
            ("plasmarc", "Theme", "name"),
            ("kwinrc", "org.kde.kdecoration2", "library"), ("kwinrc", "org.kde.kdecoration2", "theme")]
    if theme:
        for e in theme.data.get("behavior", {}).get("config", []):
            keys.append((e["file"], e["group"], e["key"]))
    return list(dict.fromkeys(keys))


# ---- snapshots (capture / restore) ------------------------------------------

def capture_state(label: str = "") -> Path:
    """Snapshot everything an apply may change. Returns the snapshot directory."""
    snap = state_dir() / time.strftime("%Y%m%d-%H%M%S")
    n = 0
    while snap.exists():
        n += 1
        snap = state_dir() / f"{time.strftime('%Y%m%d-%H%M%S')}-{n}"
    snap.mkdir(parents=True)
    keys = []
    for file, group, key in _tracked_keys(None) + _tracked_keys_all():
        keys.append({"file": file, "group": group, "key": key, "value": _read_key(file, group, key)})
    files = {}
    for name in (APPLETSRC, "plasmashellrc"):
        src = _config_home() / name
        if src.is_file():
            shutil.copy2(src, snap / name)
            files[name] = True
    meta = {"label": label, "time": int(time.time()), "keys": keys, "files": files,
            "selection": util.load_json(selection_file(), {}), "session": session_type()}
    util.write(snap / "state.json", json.dumps(meta, indent=2) + "\n")
    _prune_snapshots()
    return snap


def _tracked_keys_all() -> list[tuple[str, str, str]]:
    seen = []
    for t in discover():
        seen += _tracked_keys(t)
    return seen


def _prune_snapshots() -> None:
    snaps = list_snapshots()
    for old in snaps[KEEP_SNAPSHOTS:]:
        shutil.rmtree(old, ignore_errors=True)


def list_snapshots() -> list[Path]:
    base = state_dir()
    if not base.is_dir():
        return []
    return sorted((p for p in base.iterdir() if (p / "state.json").is_file()), reverse=True)


def _stop_plasmashell(runner: _Runner) -> bool:
    if _find_tool("systemctl") and _run(["systemctl", "--user", "is-active", "plasma-plasmashell.service"], 10)[0] == 0:
        return runner.step("Stop plasmashell", ["systemctl", "--user", "stop", "plasma-plasmashell.service"])
    tool = _find_tool("kquitapp6")
    if not tool:
        return runner.add("Stop plasmashell", "fail", "kquitapp6 is not installed.")
    return runner.step("Stop plasmashell", [tool, "plasmashell"], timeout=30)


def _start_plasmashell(runner: _Runner) -> bool:
    if _find_tool("systemctl") and _run(["systemctl", "--user", "cat", "plasma-plasmashell.service"], 10)[0] == 0:
        return runner.step("Start plasmashell", ["systemctl", "--user", "start", "plasma-plasmashell.service"])
    tool = _find_tool("kstart")
    if not tool:
        return runner.add("Start plasmashell", "fail", "Neither systemd user units nor kstart is available.")
    return runner.step("Start plasmashell", [tool, "plasmashell"])


def restore_snapshot(snap: Path, log=None) -> Result:
    """Put back the keys and the Plasma layout recorded in a snapshot."""
    r = _Runner(log)
    meta = util.load_json(snap / "state.json")
    if not isinstance(meta, dict):
        r.add("Read snapshot", "fail", f"{snap} is not a valid snapshot.")
        return r.result
    for e in meta.get("keys", []):
        if e["file"] not in CONFIG_FILES or not KEY_RE.match(e["group"]) or not KEY_RE.match(e["key"]):
            continue
        code, msg = _write_key(e["file"], e["group"], e["key"], e["value"])
        if code != 0:
            r.add(f"Restore {e['file']} {e['group']}/{e['key']}", "fail", msg)
    r.add("Restore settings", "ok", f"{len(meta.get('keys', []))} settings checked")
    saved = snap / APPLETSRC
    if saved.is_file():
        if plasmashell_running() and _stop_plasmashell(r):
            try:
                dest = _config_home() / APPLETSRC
                shutil.copy2(saved, dest)
                if (snap / "plasmashellrc").is_file():
                    shutil.copy2(snap / "plasmashellrc", _config_home() / "plasmashellrc")
                r.add("Restore Plasma layout", "ok", f"{dest}")
            except OSError as exc:
                r.add("Restore Plasma layout", "fail", str(exc))
            _start_plasmashell(r)
        elif not plasmashell_running():
            r.add("Restore Plasma layout", "fail", "plasmashell is not running; layout was not restored.")
    # Re-apply live where tools exist so the running session follows.
    live = {k: v for k, v in ((f"{e['file']}/{e['group']}/{e['key']}", e["value"]) for e in meta.get("keys", []))}
    scheme = live.get("kdeglobals/General/ColorScheme")
    if scheme and _find_tool("plasma-apply-colorscheme"):
        r.step("Re-apply colour scheme", ["plasma-apply-colorscheme", scheme], required=False)
    style = live.get("plasmarc/Theme/name")
    if style and _find_tool("plasma-apply-desktoptheme"):
        r.step("Re-apply Plasma style", ["plasma-apply-desktoptheme", style], required=False)
    cursor = live.get("kcminputrc/Mouse/cursorTheme")
    if cursor and _find_tool("plasma-apply-cursortheme"):
        r.step("Re-apply cursor theme", ["plasma-apply-cursortheme", cursor], required=False)
    _notify_all(r)
    sel = meta.get("selection")
    if isinstance(sel, dict) and sel:
        util.save_json(selection_file(), sel)
    elif selection_file().exists():
        selection_file().unlink()
    return r.result


def restore_previous(log=None) -> Result:
    snaps = list_snapshots()
    if not snaps:
        res = Result(ok=False, message="There is no previous desktop state to restore.")
        return res
    res = restore_snapshot(snaps[0], log)
    if res.ok:
        shutil.rmtree(snaps[0], ignore_errors=True)
        res.message = "Previous desktop state restored."
    return res


# ---- applying ---------------------------------------------------------------

def current_selection() -> dict:
    data = util.load_json(selection_file(), {})
    return data if isinstance(data, dict) else {}


def _copy_tree(src: Path, dest: Path) -> None:
    """Copy a directory of regular files only (symlinks are never followed)."""
    if dest.exists():
        shutil.rmtree(dest)
    for item in src.rglob("*"):
        if item.is_symlink():
            continue
        target = dest / item.relative_to(src)
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        elif item.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)


def install_assets(theme: Theme, vid: str) -> dict:
    """Install colour scheme, Plasma style, sounds, wallpaper and start icon under ~/.local/share."""
    v = theme.variants[vid]
    data = _data_home()
    out = {}
    scheme_dst = data / "color-schemes" / f"{v['color_scheme']}.colors"
    scheme_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(theme.path / v["color_scheme_file"], scheme_dst)
    out["color_scheme"] = str(scheme_dst)
    style_dst = data / "plasma/desktoptheme" / v["plasma_style"]
    generated = theme.path / v["plasma_style_dir"]
    base = _base_style_dir(theme)
    if base is not None:
        # A desktop theme needs the full widget artwork, not only a colours
        # file. Start from the matching Breeze style, then overlay Aureon's
        # generated colours and identity.
        if style_dst.exists():
            shutil.rmtree(style_dst)
        shutil.copytree(base, style_dst)
        for item in generated.rglob("*"):
            if item.is_file():
                target = style_dst / item.relative_to(generated)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, target)
    else:
        _copy_tree(generated, style_dst)
    out["plasma_style"] = str(style_dst)
    snd = theme.data["appearance"].get("sounds")
    if snd:
        dst = data / "sounds" / snd["theme"]
        _copy_tree(theme.path / snd["dir"], dst)
        out["sounds"] = str(dst)
    wall_dst = data / "aureon/wallpapers" / f"{theme.id}-{vid}{Path(v['wallpaper']).suffix}"
    wall_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(theme.path / v["wallpaper"], wall_dst)
    out["wallpaper"] = str(wall_dst)
    if v.get("start_icon") and (theme.path / v["start_icon"]).is_file():
        icon_dst = data / "aureon/icons" / f"{theme.id}-{vid}.svg"
        icon_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(theme.path / v["start_icon"], icon_dst)
        out["start_icon"] = str(icon_dst)
    return out


def _layout_script(theme: Theme, vid: str, icon: str) -> str:
    layout = theme.data["layout"]
    v = theme.variants[vid]
    home = str(_home())
    cfg = {
        "launcher": layout.get("launcher", "kickoff"),
        "icon": icon,
        "pinned": layout.get("pinned", []),
        "alignment": v.get("alignment", layout.get("alignment", "left")),
        "panel_height": layout.get("panel_height", 2.4),
        "floating": bool(layout.get("floating", False)),
        "translucent": bool(layout.get("translucent", False)),
        "task_text": bool(layout.get("task_text", False)),
        "tray": layout.get("tray", "full"),
        "places": [p.replace("$HOME", home) for p in layout.get("places", [])],
    }
    body = (theme.path / layout["script"]).read_text()
    return f"var AUREON = {json.dumps(cfg)};\n{body}"


def _first_installed(candidates: list[str], installed: list[str]) -> str | None:
    return next((c for c in candidates if c in installed), None)


def _preflight(theme: Theme, r: _Runner) -> bool:
    dep = dependencies(theme)
    sess = session_type()
    if sess == "none":
        r.add("Session check", "fail", "No graphical session (DISPLAY/WAYLAND_DISPLAY unset). "
              "Run the Theme Manager inside the Plasma desktop.")
        return False
    r.add("Session check", "ok", f"{sess} session")
    if dep["missing_tools"]:
        r.add("Tool check", "fail", "Missing tools: " + ", ".join(dep["missing_tools"]))
        return False
    if dep["missing_plasmoids"]:
        r.add("Widget check", "fail", "Missing Plasma widgets: " + ", ".join(dep["missing_plasmoids"]))
        return False
    r.add("Dependency check", "ok", "; ".join(dep["notes"]) or "all required components present")
    if not plasmashell_running():
        r.add("Plasma shell", "fail", "plasmashell is not running, so the panel layout cannot be applied.")
        return False
    return True


def apply(theme_id: str, variant: str | None = None, overrides: dict | None = None,
          log=None, rollback: bool = True) -> Result:
    """Apply a theme. Every step reports real tool output; failure rolls back."""
    r = _Runner(log)
    overrides = overrides or {}
    try:
        theme = get(theme_id)
        vid = theme.variant_id(variant)
    except ThemeError as exc:
        r.add("Select theme", "fail", str(exc))
        return r.result
    for key in ("icons", "cursor", "sound"):
        if key in overrides and overrides[key] and not NAME_RE.match(str(overrides[key])):
            r.add("Validate options", "fail", f"Invalid {key} name.")
            return r.result
    if not _preflight(theme, r):
        r.result.message = "Nothing was changed."
        return r.result
    try:
        snap = capture_state(f"before {theme.id}/{vid}")
    except (ThemeError, OSError) as exc:
        r.add("Save current state", "fail", str(exc))
        r.result.message = "Nothing was changed."
        return r.result
    r.add("Save current state", "ok", str(snap))
    v = theme.variants[vid]
    app = theme.data["appearance"]
    try:
        assets = install_assets(theme, vid)
    except OSError as exc:
        r.add("Install theme files", "fail", str(exc))
        return _recover(r, snap, rollback)
    r.add("Install theme files", "ok", f"{theme.name} / {v['name']} -> {_data_home()}")

    r.step("Colour scheme", ["plasma-apply-colorscheme", v["color_scheme"]])
    r.step("Plasma style", ["plasma-apply-desktoptheme", _plasma_style(theme, v)])

    icon = overrides.get("icons") or _first_installed(app["icons"], installed_icon_themes())
    changeicons = _find_tool("plasma-changeicons")
    if icon and changeicons:
        r.step("Icon theme", [changeicons, icon], required=False)
    elif icon:
        code, msg = _write_key("kdeglobals", "Icons", "Theme", icon)
        r.add("Icon theme", "ok" if code == 0 else "warn", msg or f"written ({icon}); applies to new windows")
    else:
        r.add("Icon theme", "warn", "No preferred icon theme installed; kept the current one.")

    cursor = overrides.get("cursor") or _first_installed(app["cursor"]["candidates"], installed_cursor_themes())
    if cursor:
        size = str(int(overrides.get("cursor_size") or app["cursor"].get("size", 24)))
        code, msg = _write_key("kcminputrc", "Mouse", "cursorSize", size)
        r.add("Cursor size", "ok" if code == 0 else "warn", msg or size)
        r.step("Cursor theme", ["plasma-apply-cursortheme", cursor], required=False)
    else:
        r.add("Cursor theme", "warn", "No preferred cursor theme installed; kept the current one.")

    snd = app.get("sounds")
    sound = overrides.get("sound") or (snd["theme"] if snd else None)
    if sound:
        code, msg = _write_key("kdeglobals", "Sounds", "Theme", sound)
        r.add("Sound theme", "ok" if code == 0 else "fail", msg or sound)

    for e in theme.data.get("behavior", {}).get("config", []):
        code, msg = _write_key(e["file"], e["group"], e["key"], e["value"])
        r.add(f"Behaviour {e['file']}:{e['group']}/{e['key']}", "ok" if code == 0 else "fail", msg or e["value"])
    # Window decoration: pick from theme definition.
    deco = app.get("window_decoration")
    if deco:
        for key, val in (("library", deco["library"]), ("theme", deco["theme"])):
            code, msg = _write_key("kwinrc", "org.kde.kdecoration2", key, val)
            if code != 0:
                r.add(f"Window decoration {key}", "fail", msg)
        r.add("Window decoration", "ok", f"{deco['library']} / {deco['theme']}")
    _notify_all(r)

    script = _layout_script(theme, vid, assets.get("start_icon", ""))
    qdbus = _qdbus()
    r.step("Panel layout", [qdbus, "org.kde.plasmashell", "/PlasmaShell",
                            "org.kde.PlasmaShell.evaluateScript", script], timeout=90)

    wall = overrides.get("wallpaper") or assets["wallpaper"]
    if overrides.get("wallpaper") and not Path(wall).is_file():
        r.add("Wallpaper", "fail", f"Wallpaper not found: {wall}")
    else:
        r.step("Wallpaper", ["plasma-apply-wallpaperimage", wall])

    if not r.result.ok:
        return _recover(r, snap, rollback)
    sel = {"theme": theme.id, "variant": vid, "overrides": overrides, "applied": int(time.time()),
           "session": session_type()}
    util.save_json(selection_file(), sel)
    r.add("Save selection", "ok", str(selection_file()))
    r.result.message = f"Applied {theme.name} ({v['name']})."
    return r.result


def _recover(r: _Runner, snap: Path, rollback: bool) -> Result:
    if rollback:
        r.add("Rolling back", "ok", "A step failed; restoring the previous desktop state.")
        back = restore_snapshot(snap, r.log)
        r.result.steps += back.steps
        r.result.message = ("Apply failed. Previous state " +
                            ("restored." if back.ok else "could only be partly restored: see steps above."))
        if back.ok:
            shutil.rmtree(snap, ignore_errors=True)
    else:
        r.result.message = f"Apply failed. A snapshot was kept at {snap}."
    r.result.ok = False
    return r.result


def reset_defaults(log=None) -> Result:
    """Return to the Aureon default theme and variant, clearing user overrides."""
    try:
        t = default_theme()
    except ThemeError as exc:
        res = Result(ok=False)
        res.steps.append({"name": "Select default", "status": "fail", "output": str(exc)})
        return res
    return apply(t.id, t.data["default_variant"], {}, log)


# ---- import / export --------------------------------------------------------

def export_theme(theme_id: str, dest) -> Path:
    theme = get(theme_id)
    dest = Path(dest)
    if dest.suffix != ".zip":
        dest = dest.with_name(dest.name + ".zip")
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in sorted(theme.path.rglob("*")):
            if item.is_file() and not item.is_symlink():
                zf.write(item, f"{theme.id}/{item.relative_to(theme.path)}")
    return dest


def _check_member(info: zipfile.ZipInfo) -> PurePosixPath:
    name = info.filename
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts or "\\" in name or "\x00" in name or re.match(r"^[A-Za-z]:", name):
        raise ThemeError(f"Unsafe path in archive: {name!r}")
    if stat.S_ISLNK(info.external_attr >> 16):
        raise ThemeError(f"Archive contains a symbolic link: {name!r}")
    if not info.is_dir() and p.suffix.lower() not in IMPORT_EXTS \
            and not (not p.suffix and p.name in IMPORT_NAMES):
        raise ThemeError(f"File type not allowed in a theme: {name!r}")
    return p


def import_theme(archive) -> Theme:
    """Safely install a theme zip into the user catalog. Raises ThemeError."""
    archive = Path(archive)
    try:
        zf = zipfile.ZipFile(archive)
    except (OSError, zipfile.BadZipFile) as exc:
        raise ThemeError(f"Cannot read archive: {exc}") from exc
    with zf:
        infos = zf.infolist()
        if not infos or len(infos) > MAX_IMPORT_FILES:
            raise ThemeError("Archive is empty or has too many files.")
        if sum(i.file_size for i in infos) > MAX_IMPORT_BYTES:
            raise ThemeError("Archive is too large to be a theme.")
        parts = [_check_member(i) for i in infos]
        tops = {p.parts[0] for p in parts if p.parts}
        if len(tops) != 1:
            raise ThemeError("Archive must contain exactly one top-level theme folder.")
        top = tops.pop()
        stage = Path(tempfile.mkdtemp(prefix="aureon-theme-import-"))
        try:
            for info, p in zip(infos, parts):
                target = stage / Path(*p.parts)
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            root = stage / top
            problems = validate_dir(root)
            if problems:
                raise ThemeError("Theme is invalid: " + "; ".join(problems[:5]))
            tid = json.loads((root / "theme.json").read_text())["id"]
            if tid != top:
                raise ThemeError(f"Folder name '{top}' must match the theme id '{tid}'.")
            if any((d / tid).exists() for d in system_dirs()):
                raise ThemeError(f"'{tid}' is a built-in theme id; choose a different id.")
            dest = user_dir() / tid
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(root, dest, symlinks=False)
        finally:
            shutil.rmtree(stage, ignore_errors=True)
    return get(tid)


def remove_user_theme(theme_id: str) -> None:
    theme = get(theme_id)
    if theme.source != "user":
        raise ThemeError("Built-in themes cannot be removed.")
    if current_selection().get("theme") == theme_id:
        raise ThemeError("This theme is active; apply another theme first.")
    shutil.rmtree(theme.path)
