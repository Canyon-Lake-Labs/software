# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""APT integration for Aureon.

Uses python3-apt when available (the normal case) and falls back to the
apt-cache command line. All mutating operations go through the fixed
/usr/libexec/aureon-helper, never through a shell.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import util

HELPER = "/usr/libexec/aureon-helper"
PKG_RE = re.compile(r"^[a-z0-9][a-z0-9+.-]+$")


@dataclass
class Package:
    name: str
    version: str = ""
    installed_version: str = ""
    summary: str = ""
    description: str = ""
    section: str = ""
    homepage: str = ""
    origin: str = ""
    architecture: str = ""
    size: int = 0
    installed_size: int = 0
    is_security: bool = False
    is_installed: bool = False

    @property
    def installed(self) -> bool:
        return bool(self.installed_version) or self.is_installed

    @property
    def upgradable(self) -> bool:
        return bool(self.installed_version and self.version and
                    self.version != self.installed_version)

    @property
    def license_hint(self) -> str:
        return package_license(self.name)


def _try_apt():
    try:
        import apt  # type: ignore
        import apt_pkg  # type: ignore
        apt_pkg.init_config()
        apt_pkg.init_system()
        return apt
    except Exception:
        return None


class Apt:
    def __init__(self):
        self._apt = _try_apt()
        self._cache = None
        self._details: dict[str, Package] = {}
        self._names: list[str] | None = None

    # ---------------------------------------------------------------- cache
    def _get_cache(self):
        if self._cache is None and self._apt is not None:
            self._cache = self._apt.Cache()
        return self._cache

    def reload(self):
        self._cache = None
        self._details.clear()
        self._names = None

    def names(self) -> list[str]:
        if self._names is None:
            if self._apt is not None and self._get_cache() is not None:
                self._names = sorted(self._get_cache().keys())
            else:
                code, out, _ = util.run(["apt-cache", "pkgnames"], timeout=60)
                self._names = sorted(set(out.split())) if code == 0 else []
        return self._names

    # ---------------------------------------------------------------- detail
    def package(self, name: str) -> Package | None:
        if name in self._details:
            return self._details[name]
        cache = self._get_cache()
        if cache is not None:
            try:
                p = cache[name]
                cand = p.candidate
                inst = p.installed
                origins = [o.origin for o in (cand.origins if cand else [])]
                pkg = Package(
                    name=name,
                    version=cand.version if cand else "",
                    installed_version=inst.version if inst else "",
                    summary=(cand.summary if cand else "") or "",
                    description=(cand.description if cand else "") or "",
                    section=(cand.section if cand else "") or "",
                    homepage=(cand.homepage if cand else "") or "",
                    origin=", ".join(dict.fromkeys(origins)),
                    architecture=(cand.architecture if cand else "") or "",
                    size=(cand.size if cand else 0) or 0,
                    installed_size=(cand.installed_size if cand else 0) or 0,
                    is_security=any("security" in o.lower() for o in origins),
                    is_installed=bool(inst),
                )
                self._details[name] = pkg
                return pkg
            except KeyError:
                return None
        return self._package_cli(name)

    def _package_cli(self, name: str) -> Package | None:
        code, out, _ = util.run(["apt-cache", "show", name], timeout=20)
        if code != 0 or not out.strip():
            return None
        stanza = out.split("\n\n", 1)[0]
        fields: dict[str, str] = {}
        key = None
        for line in stanza.splitlines():
            if line.startswith(" ") and key:
                fields[key] += "\n" + line.strip()
            elif ":" in line:
                key, val = line.split(":", 1)
                fields[key] = val.strip()
        code2, pol, _ = util.run(["apt-cache", "policy", name], timeout=20)
        installed = ""
        version = fields.get("Version", "")
        m = re.search(r"Installed:\s*(\S+)", pol)
        if m and m.group(1) != "(none)":
            installed = m.group(1)
        pkg = Package(
            name=name, version=version, installed_version=installed,
            summary=fields.get("Description", "").splitlines()[0] if fields.get("Description") else "",
            description=fields.get("Description", ""), section=fields.get("Section", ""),
            homepage=fields.get("Homepage", ""), architecture=fields.get("Architecture", ""),
            size=int(fields.get("Size", "0") or 0),
            installed_size=int(fields.get("Installed-Size", "0") or 0) * 1024,
        )
        self._details[name] = pkg
        return pkg

    # ---------------------------------------------------------------- search
    def _index(self) -> list[dict]:
        """Lightweight name/section/summary index built once from apt-cache."""
        if getattr(self, "_idx", None) is not None:
            return self._idx
        idx: list[dict] = []
        code, out, _ = util.run(["apt-cache", "dumpavail"], timeout=180)
        if code == 0:
            for stanza in out.split("\n\n"):
                fields: dict[str, str] = {}
                key = ""
                for line in stanza.splitlines():
                    if line.startswith(" ") and key:
                        fields[key] += " " + line.strip()
                    elif ":" in line:
                        key, val = line.split(":", 1)
                        fields[key] = val.strip()
                name = fields.get("Package")
                if name:
                    idx.append({
                        "name": name,
                        "section": fields.get("Section", ""),
                        "summary": fields.get("Description", "").splitlines()[0]
                                   if fields.get("Description") else "",
                    })
        self._idx = idx
        return idx

    def search(self, query: str = "", section: str = "", limit: int = 250) -> list[Package]:
        q = query.strip().lower()
        results: list[Package] = []
        seen: set[str] = set()
        for row in self._index():
            if q and q not in row["name"] and q not in row["summary"].lower():
                continue
            if section and section.lower() not in row["section"].lower():
                continue
            if row["name"] in seen:
                continue
            seen.add(row["name"])
            pkg = self.package(row["name"])
            if pkg:
                results.append(pkg)
            if len(results) >= limit:
                break
        results.sort(key=lambda p: (not p.installed, p.name))
        return results

    def by_section(self, section: str, limit: int = 300) -> list[Package]:
        return self.search("", section=section, limit=limit)

    def installed(self) -> list[Package]:
        cache = self._get_cache()
        out = []
        if cache is not None:
            for name in self.names():
                try:
                    if cache[name].installed:
                        p = self.package(name)
                        if p:
                            out.append(p)
                except KeyError:
                    continue
        return sorted(out, key=lambda p: p.name)

    def upgradable(self) -> list[Package]:
        cache = self._get_cache()
        out = []
        if cache is not None:
            for name in self.names():
                try:
                    if cache[name].is_upgradable:
                        p = self.package(name)
                        if p:
                            out.append(p)
                except KeyError:
                    continue
        else:
            code, output, _ = util.run(["apt", "list", "--upgradable"], timeout=60)
            if code == 0:
                for line in output.splitlines()[1:]:
                    name = line.split("/", 1)[0]
                    p = self.package(name)
                    if p:
                        out.append(p)
        return sorted(out, key=lambda p: (not p.is_security, p.name))

    def is_installed(self, name: str) -> bool:
        cache = self._get_cache()
        if cache is not None:
            try:
                return bool(cache[name].installed)
            except KeyError:
                return False
        p = self.package(name)
        return bool(p and p.installed_version)

    # ---------------------------------------------------------------- actions
    def update(self) -> tuple[int, str]:
        code, out, err = util.run(util.privileged_command([HELPER, "apt-update"]), timeout=900)
        return code, (out + err).strip()

    def install(self, names: list[str]) -> tuple[int, str]:
        names = [n for n in names if PKG_RE.match(n)]
        if not names:
            return 2, "No valid package names supplied."
        code, out, err = util.run(util.privileged_command([HELPER, "apt-install", *names]), timeout=3600)
        return code, (out + err).strip()

    def remove(self, names: list[str]) -> tuple[int, str]:
        names = [n for n in names if PKG_RE.match(n)]
        if not names:
            return 2, "No valid package names supplied."
        code, out, err = util.run(util.privileged_command([HELPER, "apt-remove", *names]), timeout=1800)
        return code, (out + err).strip()

    def upgrade(self, full: bool = False) -> tuple[int, str]:
        action = "apt-full-upgrade" if full else "apt-upgrade"
        code, out, err = util.run(util.privileged_command([HELPER, action]), timeout=7200)
        return code, (out + err).strip()

    def check(self) -> tuple[int, str]:
        """Read-only package database check (no APT/dpkg lock required)."""
        code, out, err = util.run(["dpkg", "--audit"], timeout=120)
        text = (out + err).strip()
        if code != 0:
            return 1, text or "dpkg --audit failed."
        if text:
            return 1, text
        return 0, "Package database is consistent."

    def fix(self) -> tuple[int, str]:
        code, out, err = util.run(util.privileged_command([HELPER, "apt-fix"]), timeout=1800)
        return code, (out + err).strip()

    def configure_pending(self) -> tuple[int, str]:
        code, out, err = util.run(util.privileged_command([HELPER, "dpkg-configure"]), timeout=1800)
        return code, (out + err).strip()

    def autoremove(self) -> tuple[int, str]:
        code, out, err = util.run(util.privileged_command([HELPER, "apt-autoremove"]), timeout=1800)
        return code, (out + err).strip()

    # ---------------------------------------------------------------- history
    def history(self, limit: int = 60) -> list[dict]:
        entries: list[dict] = []
        for path in ("/var/log/apt/history.log", "/var/log/apt/history.log.1.gz"):
            p = Path(path)
            if not p.exists():
                continue
            if p.suffix == ".gz":
                code, out, _ = util.run(["zcat", str(p)], timeout=20)
                text = out if code == 0 else ""
            else:
                text = util.read(p)
            for stanza in text.split("\n\n"):
                entry: dict[str, str] = {}
                for line in stanza.splitlines():
                    if ":" in line:
                        k, v = line.split(":", 1)
                        entry[k.strip()] = v.strip()
                if entry:
                    entries.append(entry)
        entries.sort(key=lambda e: e.get("Start-Date", ""), reverse=True)
        return entries[:limit]

    def sources(self) -> list[dict]:
        out: list[dict] = []
        for directory in ("/etc/apt/sources.list.d",):
            for path in sorted(Path(directory).glob("*")):
                if path.suffix not in (".list", ".sources"):
                    continue
                text = util.read(path)
                entry: dict = {"file": str(path), "type": path.suffix.lstrip("."),
                               "uris": [], "suites": [], "components": [], "enabled": True}
                if path.suffix == ".sources":
                    for line in text.splitlines():
                        if ":" not in line:
                            continue
                        k, v = line.split(":", 1)
                        k, v = k.strip().lower(), v.strip()
                        if k == "uris":
                            entry["uris"] += v.split()
                        elif k == "suites":
                            entry["suites"] += v.split()
                        elif k == "components":
                            entry["components"] += v.split()
                        elif k == "enabled":
                            entry["enabled"] = v.lower() != "no"
                else:
                    for line in text.splitlines():
                        line = line.strip()
                        if not line or line.startswith("#"):
                            continue
                        parts = line.split()
                        if len(parts) >= 4 and parts[0] in ("deb", "deb-src"):
                            entry["uris"].append(parts[1])
                            entry["suites"].append(parts[2])
                            entry["components"] += parts[3:]
                out.append(entry)
        for path in ("/etc/apt/sources.list",):
            if Path(path).exists() and Path(path).stat().st_size:
                out.append({"file": path, "type": "list", "uris": ["see file"],
                            "suites": [], "components": [], "enabled": True})
        return out


def package_license(name: str) -> str:
    """Best-effort license summary from the installed copyright file."""
    if not PKG_RE.match(name or ""):
        return ""
    path = Path("/usr/share/doc") / name / "copyright"
    if not path.exists():
        return ""
    text = util.read(path, "")[:8000]
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for ln in lines:
        low = ln.lower()
        if low.startswith("license:"):
            return ln.split(":", 1)[1].strip()
    for ln in lines:
        if "license" in ln.lower() and len(ln) < 120:
            return ln
    return lines[0] if lines else ""


APT = Apt()
