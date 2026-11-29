# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Real audio inventory and diagnostics for Aureon.

The module reads ALSA, PipeWire, WirePlumber, systemd and package state. It
never invents devices: every value below comes from a command or a kernel/sysfs
file. Mutation is limited to selecting an existing PipeWire default device.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import util

SOF_PATHS = (
    Path("/usr/lib/firmware/intel/sof"),
    Path("/lib/firmware/intel/sof"),
)
UCM_PATHS = (
    Path("/usr/share/alsa/ucm2"),
    Path("/usr/share/alsa/ucm"),
)


@dataclass
class Card:
    index: int
    name: str
    driver: str
    detail: str = ""


@dataclass
class Device:
    kind: str
    name: str
    description: str = ""
    default: bool = False


@dataclass
class Check:
    name: str
    state: str  # ok, warning, error, unavailable
    detail: str = ""


@dataclass
class Report:
    cards: list[Card] = field(default_factory=list)
    devices: list[Device] = field(default_factory=list)
    services: dict[str, str] = field(default_factory=dict)
    checks: list[Check] = field(default_factory=list)
    missing_firmware: list[str] = field(default_factory=list)
    ucm_profiles: list[str] = field(default_factory=list)

    @property
    def healthy(self) -> bool:
        return bool(self.cards) and not any(c.state == "error" for c in self.checks)


def _out(args: list[str], timeout: int = 10) -> str:
    code, out, err = util.run(args, timeout=timeout)
    return out if code == 0 else (out or err)


def cards() -> list[Card]:
    """Parse /proc/asound/cards without depending on the card number format."""
    result: list[Card] = []
    current: Card | None = None
    for line in util.read("/proc/asound/cards").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped[0].isdigit() and "[" in stripped:
            #  0 [sofglkda7219max]: sof-glkda7219max - sof-glkda7219max
            try:
                index_s, rest = stripped.split("[", 1)
                name, rest = rest.split("]", 1)
                rest = rest.lstrip(":").strip()
                detail, _, driver = rest.partition(" - ")
                current = Card(int(index_s), name.strip(), driver.strip() or detail.strip(), detail.strip())
                result.append(current)
            except (ValueError, IndexError):
                continue
        elif current is not None:
            current.detail = (current.detail + " " + stripped).strip()
    return result


def services() -> dict[str, str]:
    result = {}
    for unit in ("pipewire", "pipewire-pulse", "wireplumber", "alsa-state"):
        code, out, _ = util.run(["systemctl", "is-active", unit], timeout=5)
        result[unit] = out.strip() if code == 0 else "inactive"
    return result


def _pactl_devices(kind: str, default: str) -> list[Device]:
    code, out, _ = util.run(["pactl", "list", "short", kind], timeout=10)
    if code != 0:
        return []
    devices = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            devices.append(Device(kind, parts[1], default=parts[1] == default))
    return devices


def devices() -> list[Device]:
    code, sink, _ = util.run(["pactl", "get-default-sink"], timeout=5)
    code2, source, _ = util.run(["pactl", "get-default-source"], timeout=5)
    return (_pactl_devices("sinks", sink.strip() if code == 0 else "")
            + _pactl_devices("sources", source.strip() if code2 == 0 else ""))


def ucm_profiles() -> list[str]:
    found: list[str] = []
    for base in UCM_PATHS:
        if not base.exists():
            continue
        for conf in sorted(base.rglob("*.conf")):
            rel = str(conf.relative_to(base))
            if rel not in found:
                found.append(rel)
    return found


def missing_firmware() -> list[str]:
    """Extract firmware names from genuine kernel log lines, if readable."""
    code, out, _ = util.run(["dmesg", "--ctime"], timeout=10)
    if code != 0:
        return []
    missing = []
    for line in out.splitlines():
        low = line.lower()
        if ("firmware" in low or "sof" in low) and ("failed" in low or "error" in low or "-2" in low):
            # Keep the path/name, not the whole log line.
            for token in line.split():
                token = token.strip("[](),;")
                if token.endswith((".ri", ".bin", ".ucode", ".tplg")):
                    missing.append(token)
    return sorted(set(missing))


def sof_files() -> dict[str, bool]:
    result = {}
    for base in SOF_PATHS:
        if not base.exists():
            continue
        for name in ("community/sof-glk.ri", "community/sof-apl.ri",
                     "intel-signed/sof-apl.ri"):
            result[f"{base}/{name}"] = (base / name).exists()
    return result


def _installed(package: str) -> bool:
    code, _, _ = util.run(["dpkg-query", "-W", "-f=${Status}", package], timeout=5)
    return code == 0


def diagnose() -> Report:
    report = Report(cards=cards(), services=services(), devices=devices(),
                    missing_firmware=missing_firmware(), ucm_profiles=ucm_profiles())
    if report.cards:
        report.checks.append(Check("ALSA cards", "ok", f"{len(report.cards)} card(s) exposed"))
    else:
        report.checks.append(Check("ALSA cards", "error", "No ALSA card is exposed; audio cannot play"))

    for unit, state in report.services.items():
        if unit in ("pipewire", "wireplumber") and state != "active":
            report.checks.append(Check(unit, "warning", f"{state}; log out and back in after installing audio services"))
        elif state == "active":
            report.checks.append(Check(unit, "ok", "active"))

    if report.devices:
        report.checks.append(Check("PipeWire devices", "ok",
                                   f"{sum(d.kind == 'sinks' for d in report.devices)} output, "
                                   f"{sum(d.kind == 'sources' for d in report.devices)} input"))
    else:
        report.checks.append(Check("PipeWire devices", "warning",
                                   "No sink/source reported; check `pactl info` and WirePlumber"))

    sof = sof_files()
    if not sof:
        report.checks.append(Check("SOF firmware", "warning",
                                   "firmware-sof-signed is not installed or not visible"))
    else:
        missing_glk = [p for p, present in sof.items() if p.endswith("sof-glk.ri") and not present]
        if missing_glk:
            report.checks.append(Check("SOF Gemini Lake", "error",
                                       "community/sof-glk.ri is missing; the GLK kernel cannot load community firmware"))
        else:
            report.checks.append(Check("SOF firmware", "ok", "SOF firmware directories are present"))

    if report.ucm_profiles:
        report.checks.append(Check("ALSA UCM", "ok", f"{len(report.ucm_profiles)} profile file(s) found"))
    else:
        report.checks.append(Check("ALSA UCM", "warning", "No UCM profiles found; install alsa-ucm-conf"))

    for pkg in ("pipewire", "wireplumber", "alsa-ucm-conf", "firmware-sof-signed"):
        if not _installed(pkg):
            report.checks.append(Check(pkg, "warning", "package is not installed"))

    if report.missing_firmware:
        report.checks.append(Check("Kernel firmware requests", "warning",
                                   ", ".join(report.missing_firmware[:6])))
    return report


def set_default(kind: str, name: str) -> tuple[int, str]:
    if kind not in ("sink", "source"):
        return 2, "kind must be sink or source"
    if not name or len(name) > 200:
        return 2, "invalid device name"
    code, out, err = util.run(["pactl", f"set-default-{kind}", name], timeout=15)
    return code, (out + err).strip() or f"Default {kind} set to {name}"
