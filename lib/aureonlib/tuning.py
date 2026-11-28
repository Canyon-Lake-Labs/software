# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Capability-gated hardware tuning for Aureon Performance Tuner.

Safety model:

* Only interfaces the kernel/driver explicitly exposes are written.
* No voltage, fan-curve, or clock writes are attempted.
* Profiles are applied manually, never at boot or login.
* The original CPU governor/EPP and power profile are captured so Reset can
  restore them.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path

from . import hardware, util

PROFILES = ("Quiet", "Balanced", "Performance", "Gaming", "Custom")


@dataclass
class TuningProfile:
    name: str
    description: str
    power_profile: str = ""
    governor: str = ""
    epp: str = ""


def builtin_profiles() -> dict[str, TuningProfile]:
    return {
        "Quiet": TuningProfile(
            "Quiet", "Lowest power draw and fan noise. Best on battery.",
            "power-saver", "powersave", "power"),
        "Balanced": TuningProfile(
            "Balanced", "Responsive everyday performance with dynamic power management.",
            "balanced", "schedutil", "balance_performance"),
        "Performance": TuningProfile(
            "Performance", "Sustained CPU and GPU performance where the firmware allows it.",
            "performance", "performance", "performance"),
        "Gaming": TuningProfile(
            "Gaming", "Same CPU and power settings as Performance; no clock or voltage writes. Install gaming tools from the Gaming profile.",
            "performance", "performance", "performance"),
    }


def _path() -> Path:
    return util.config_path("tuning.json")


def _state_path() -> Path:
    return util.config_path("tuning-defaults.json")


def load_saved() -> dict:
    data = util.load_json(_path(), {}) or {}
    return data if isinstance(data, dict) else {}


def save_custom(profile: TuningProfile) -> None:
    data = load_saved()
    data["Custom"] = asdict(profile)
    util.save_json(_path(), data)


def profiles() -> dict[str, TuningProfile]:
    data = builtin_profiles()
    data["Custom"] = TuningProfile(
        "Custom", "A user-created profile; apply it manually.", "", "", "")
    saved = load_saved().get("Custom")
    if isinstance(saved, dict):
        try:
            data["Custom"] = TuningProfile(**saved)
        except TypeError:
            pass
    return data


def capture_defaults() -> dict:
    """Capture the pre-tuning state exactly once per user."""
    if _state_path().exists():
        return util.load_json(_state_path(), {}) or {}
    f = hardware.cpu_frequency()
    state = {"governor": f.governor, "epp": f.epp,
             "power_profile": hardware.current_power_profile()}
    util.save_json(_state_path(), state)
    return state


def defaults() -> dict:
    return util.load_json(_state_path(), {}) or {}


def capabilities() -> dict:
    f = hardware.cpu_frequency()
    bat = hardware.batteries()
    gpus = hardware.gpu_metrics()
    return {
        "cpu_governor": bool(f.governors),
        "cpu_epp": bool(f.epp_options),
        "power_profiles": bool(hardware.power_profiles()),
        "battery": bool(bat),
        "battery_health": any(b.health for b in bat),
        "fans": bool(hardware.fans()),
        "nvidia": any(g.vendor == "NVIDIA" for g in gpus),
        "amd": any(g.vendor == "AMD" for g in gpus),
        "intel": any(g.vendor == "Intel" for g in gpus),
        "gpu_tuning": False,  # v1.2 intentionally monitors only
        "governors": f.governors,
        "epp_options": f.epp_options,
        "power_profile_names": [p.name for p in hardware.power_profiles()],
        "daemons": hardware.power_daemons(),
    }


def validate(profile: TuningProfile) -> tuple[bool, list[str]]:
    caps = capabilities()
    notes = []
    if profile.power_profile and profile.power_profile not in caps["power_profile_names"]:
        notes.append(f"Power profile '{profile.power_profile}' is not supported by this system.")
    if profile.governor and profile.governor not in caps["governors"]:
        notes.append(f"CPU governor '{profile.governor}' is not exposed by this kernel.")
    if profile.epp and profile.epp not in caps["epp_options"]:
        notes.append(f"EPP setting '{profile.epp}' is not supported by this CPU.")
    daemons = caps["daemons"]
    conflict = daemons.get("tlp") == "active" and daemons.get("power-profiles-daemon") == "active"
    if conflict:
        notes.append("TLP and power-profiles-daemon are both active. Disable one before tuning.")
    hard_ok = any((caps["cpu_governor"], caps["cpu_epp"], caps["power_profiles"])) and not conflict
    return hard_ok, notes


def apply(profile: TuningProfile) -> tuple[int, str]:
    ok, notes = validate(profile)
    if not ok:
        return 2, "\n".join(notes)
    capture_defaults()
    log = []
    caps = capabilities()
    failed = 0

    def step(label: str, wanted: str, supported: bool, available: list[str] | None, setter):
        """Apply one setting; unsupported values are skipped, not fatal."""
        nonlocal failed
        if not wanted:
            return
        if not supported:
            log.append(f"Skipped {label} {wanted}: not available on this system.")
            return
        if available is not None and wanted not in available:
            log.append(f"Skipped {label} {wanted}: not offered here "
                       f"(available: {', '.join(available) or 'none'}).")
            return
        code, text = setter(wanted)
        log.append(f"{label} -> {wanted}: {'ok' if code == 0 else 'failed'}")
        if text:
            log.append(text)
        if code != 0:
            failed = failed or code

    step("power profile", profile.power_profile, caps["power_profiles"],
         caps["power_profile_names"], hardware.set_power_profile)
    step("CPU governor", profile.governor, caps["cpu_governor"],
         caps["governors"], hardware.set_cpu_governor)
    step("EPP", profile.epp, caps["cpu_epp"], caps["epp_options"], hardware.set_cpu_epp)
    log.append("GPU clock/voltage writes: not attempted (monitoring only).")
    return failed, "\n".join(log)


def reset() -> tuple[int, str]:
    state = defaults()
    if not state:
        return 2, "No captured default state is available."
    profile = TuningProfile("Reset", "Restore captured defaults",
                            power_profile=state.get("power_profile", ""),
                            governor=state.get("governor", ""),
                            epp=state.get("epp", ""))
    ok, notes = validate(profile)
    if not ok:
        return 2, "Cannot restore defaults:\n" + "\n".join(notes)
    return apply(profile)
