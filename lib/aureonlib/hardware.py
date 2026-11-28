# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Laptop, sensor, power and tuning capability detection for Aureon v1.2.

Every function here is read-only unless its name says otherwise. Privileged
writes go through the fixed Aureon helper; unsupported hardware is reported as
unsupported instead of being guessed.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import util

HELPER = "/usr/libexec/aureon-helper"
SYS = Path("/sys")


@dataclass
class Battery:
    name: str
    present: bool = False
    status: str = "Unknown"
    percentage: float = 0.0
    energy_now: float = 0.0
    energy_full: float = 0.0
    energy_design: float = 0.0
    power_now: float = 0.0
    voltage: float = 0.0
    cycles: int | None = None
    health: float | None = None
    time_left: str = ""
    charge_based: bool = False   # raw values are µAh/µA rather than µWh/µW

    def _wh(self, raw: float) -> float | None:
        if self.charge_based:
            return raw * self.voltage / 1_000_000 if self.voltage else None
        return raw / 1_000_000

    @property
    def wh_now(self) -> float | None:
        return self._wh(self.energy_now) if self.energy_now else None

    @property
    def wh_full(self) -> float | None:
        return self._wh(self.energy_full) if self.energy_full else None

    @property
    def wh_design(self) -> float | None:
        return self._wh(self.energy_design) if self.energy_design else None

    @property
    def watts(self) -> float | None:
        """Present charge/discharge power in watts, None when not reported."""
        if not self.power_now:
            return None
        return self._wh(self.power_now)

    @property
    def charging(self) -> bool:
        return self.status.lower() in ("charging", "full")


@dataclass
class Backlight:
    device: str
    current: int
    maximum: int
    percent: int
    actual_brightness: int


@dataclass
class Led:
    device: str
    name: str
    brightness: int
    maximum: int


@dataclass
class CpuFrequency:
    governor: str = ""
    driver: str = ""
    governors: list[str] = field(default_factory=list)
    min_khz: int = 0
    max_khz: int = 0
    cur_khz: int = 0
    epp: str = ""
    epp_options: list[str] = field(default_factory=list)


@dataclass
class GpuMetric:
    vendor: str
    name: str
    driver: str = ""
    utilization: float | None = None
    temperature: float | None = None
    vram_total: int = 0
    vram_used: int = 0
    power: float | None = None
    power_limit: float | None = None
    clock: float | None = None
    fan: float | None = None
    details: dict = field(default_factory=dict)


@dataclass
class Fan:
    label: str
    rpm: int


@dataclass
class SmartHealth:
    device: str
    model: str = ""
    healthy: bool | None = None
    temperature: float | None = None
    power_on_hours: int | None = None
    percentage_used: int | None = None
    attributes: list[tuple[str, str, str]] = field(default_factory=list)
    error: str = ""


@dataclass
class PowerProfile:
    name: str
    active: bool = False
    driver: str = ""


def _read(path, default=""):
    try:
        return Path(path).read_text(errors="replace").strip()
    except OSError:
        return default


def _int(path, default=0):
    try:
        return int(float(_read(path)))
    except (TypeError, ValueError):
        return default


# --------------------------------------------------------------- battery
def batteries() -> list[Battery]:
    out: list[Battery] = []
    for supply in sorted((SYS / "class/power_supply").glob("*")):
        if _read(supply / "type").lower() != "battery":
            continue
        charge_based = not (supply / "energy_full").exists()
        unit = "charge" if charge_based else "energy"
        now = _int(supply / f"{unit}_now")
        full = _int(supply / f"{unit}_full")
        design = _int(supply / f"{unit}_full_design")
        power = _int(supply / ("current_now" if charge_based else "power_now"))
        power = abs(power)  # some firmwares report discharge current as negative
        voltage = _int(supply / "voltage_now") / 1_000_000 if (supply / "voltage_now").exists() else 0
        status = _read(supply / "status", "Unknown")
        percent = _int(supply / "capacity")
        if not percent and full:
            percent = round(now * 100 / full)
        health = round(full * 100 / design, 1) if design else None
        time_left = ""
        if power > 0 and now > 0 and status.lower() == "discharging":
            minutes = int(now / power * 60)
            time_left = f"{minutes // 60}h {minutes % 60:02d}m"
        elif power > 0 and status.lower() == "charging" and full > now:
            minutes = int((full - now) / power * 60)
            time_left = f"{minutes // 60}h {minutes % 60:02d}m to full"
        cycles = None
        for c in (supply / "cycle_count",):
            if c.exists():
                cycles = _int(c)
        out.append(Battery(name=supply.name, present=True, status=status,
                           percentage=percent, energy_now=now, energy_full=full,
                           energy_design=design, power_now=power, voltage=voltage,
                           cycles=cycles, health=health, time_left=time_left,
                           charge_based=charge_based))
    return out


def ac_online() -> bool | None:
    """Return AC state, or None when the firmware exposes no AC supply."""
    found = False
    for supply in (SYS / "class/power_supply").glob("*"):
        if _read(supply / "type").lower() in ("mains", "ac", "usb"):
            found = True
            if _read(supply / "online") == "1":
                return True
    return False if found else None


# ------------------------------------------------------------- backlight
def backlights() -> list[Backlight]:
    out = []
    for dev in sorted((SYS / "class/backlight").glob("*")):
        maximum = _int(dev / "max_brightness")
        current = _int(dev / "brightness")
        actual = _int(dev / "actual_brightness") or current
        if maximum <= 0:
            continue
        out.append(Backlight(dev.name, current, maximum,
                             round(current * 100 / maximum), actual))
    return out


def keyboard_leds() -> list[Led]:
    out = []
    for dev in sorted((SYS / "class/leds").glob("*")):
        name = dev.name.lower()
        if not any(tag in name for tag in ("kbd", "keyboard", "::capslock", "::numlock", "::scrolllock")):
            continue
        maximum = _int(dev / "max_brightness")
        if maximum <= 0:
            continue
        out.append(Led(dev.name, dev.name, _int(dev / "brightness"), maximum))
    # Prefer real keyboard backlights over LED indicators for the main slider.
    out.sort(key=lambda l: (0 if any(t in l.name.lower() for t in ("kbd", "keyboard")) else 1, l.name))
    return out


def set_backlight(device: str, percent: int) -> tuple[int, str]:
    percent = max(1, min(100, int(percent)))
    code, out, err = util.run(util.privileged_command(
        [HELPER, "backlight-set", device, str(percent)]), timeout=30)
    return code, (out + err).strip()


def set_led(device: str, value: int) -> tuple[int, str]:
    code, out, err = util.run(util.privileged_command(
        [HELPER, "led-set", device, str(max(0, int(value)))]), timeout=30)
    return code, (out + err).strip()


# ------------------------------------------------------------- CPU freq
def cpu_frequency() -> CpuFrequency:
    base = SYS / "devices/system/cpu/cpu0/cpufreq"
    f = CpuFrequency(
        governor=_read(base / "scaling_governor"),
        driver=_read(base / "scaling_driver"),
        governors=_read(base / "scaling_available_governors").split(),
        min_khz=_int(base / "scaling_min_freq"),
        max_khz=_int(base / "scaling_max_freq"),
        cur_khz=_int(base / "scaling_cur_freq") or _int(base / "cpuinfo_cur_freq"),
    )
    epp = SYS / "devices/system/cpu/cpu0/cpufreq/energy_performance_preference"
    if epp.exists():
        f.epp = _read(epp)
        f.epp_options = _read(epp.parent / "energy_performance_available_preferences").split()
    return f


def set_cpu_governor(governor: str) -> tuple[int, str]:
    code, out, err = util.run(util.privileged_command(
        [HELPER, "cpu-governor", governor]), timeout=60)
    return code, (out + err).strip()


def set_cpu_epp(value: str) -> tuple[int, str]:
    code, out, err = util.run(util.privileged_command(
        [HELPER, "cpu-epp", value]), timeout=60)
    return code, (out + err).strip()


# ------------------------------------------------------------- GPU data
def _hwmon_for(device: Path):
    for hw in sorted(device.glob("hwmon/hwmon*")):
        yield hw


def gpu_metrics() -> list[GpuMetric]:
    from .system import gpus
    metrics: list[GpuMetric] = []
    nv = _nvidia_metrics()
    if nv:
        metrics.extend(nv)
    for gpu in gpus():
        if gpu.vendor == "NVIDIA" and nv:
            continue
        dev = SYS / "bus/pci/devices" / gpu.pci_id if gpu.pci_id else None
        m = GpuMetric(vendor=gpu.vendor, name=gpu.model, driver=gpu.kernel_module)
        if dev and dev.exists():
            busy = _int(dev / "gpu_busy_percent", -1)
            if busy >= 0:
                m.utilization = float(busy)
            total = _int(dev / "mem_info_vram_total")
            used = _int(dev / "mem_info_vram_used")
            if total:
                m.vram_total, m.vram_used = total, used
            if gpu.vendor == "Intel":
                cur = _int(dev / "gt_cur_freq_mhz")
                mx = _int(dev / "gt_max_freq_mhz")
                if cur:
                    m.clock = float(cur)
                    m.details["max_clock_mhz"] = str(mx)
            for hw in _hwmon_for(dev):
                if m.temperature is None:
                    t = _int(hw / "temp1_input")
                    if t:
                        m.temperature = t / 1000
                if m.power is None:
                    p = _int(hw / "power1_average") or _int(hw / "power1_input")
                    if p:
                        m.power = p / 1_000_000
                if m.fan is None:
                    fan = _int(hw / "fan1_input")
                    if fan:
                        m.fan = float(fan)
            sclk = _read(dev / "pp_dpm_sclk")
            if sclk:
                m.details["sclk"] = sclk
            level = _read(dev / "power_dpm_force_performance_level")
            if level:
                m.details["amd_performance_level"] = level
            profile = _read(dev / "pp_power_profile_mode")
            if profile:
                m.details["amd_power_profile"] = profile
        if gpu.vendor == "Unknown":
            continue
        metrics.append(m)
    return metrics


def _nvidia_metrics() -> list[GpuMetric]:
    if not util.which("nvidia-smi"):
        return []
    fields = "name,driver_version,memory.total,memory.used,utilization.gpu,temperature.gpu,power.draw,power.limit,clocks.current.graphics,fan.speed"
    code, out, _ = util.run(["nvidia-smi", f"--query-gpu={fields}",
                             "--format=csv,noheader,nounits"], timeout=20)
    if code != 0:
        return []
    metrics = []
    for line in out.strip().splitlines():
        p = [x.strip() for x in line.split(",")]
        if len(p) < 10:
            continue
        def num(v):
            try:
                return float(v)
            except ValueError:
                return None
        metrics.append(GpuMetric(
            vendor="NVIDIA", name=p[0], driver="nvidia " + p[1],
            vram_total=int(float(p[2])) * 1024 * 1024 if p[2] not in ("[N/A]", "") else 0,
            vram_used=int(float(p[3])) * 1024 * 1024 if p[3] not in ("[N/A]", "") else 0,
            utilization=num(p[4]), temperature=num(p[5]), power=num(p[6]),
            power_limit=num(p[7]), clock=num(p[8]), fan=num(p[9]),
            details={"source": "nvidia-smi"}))
    return metrics


# ------------------------------------------------------------- sensors
def fans() -> list[Fan]:
    out = []
    for hw in sorted((SYS / "class/hwmon").glob("hwmon*")):
        chip = _read(hw / "name", hw.name)
        for fan in sorted(hw.glob("fan*_input")):
            rpm = _int(fan)
            if rpm <= 0:
                continue
            label_path = Path(str(fan).replace("_input", "_label"))
            label = _read(label_path, f"{chip} {fan.stem}")
            out.append(Fan(label=label, rpm=rpm))
    return out


def thermal_throttle() -> dict:
    data = {}
    for hw in sorted((SYS / "class/hwmon").glob("hwmon*")):
        chip = _read(hw / "name", hw.name)
        for t in sorted(hw.glob("temp*_input")):
            temp = _int(t) / 1000
            label_path = Path(str(t).replace("_input", "_label"))
            label = _read(label_path, f"{chip} temp{t.stem[4:]}")
            crit = _int(str(t).replace("_input", "_crit"))
            data[label] = {"celsius": temp, "critical": crit / 1000 if crit else None}
    # Package/core throttling counters exposed by Intel/AMD
    counters = {}
    for cpu in (SYS / "devices/system/cpu").glob("cpu[0-9]*"):
        for name in ("thermal_throttle/core_throttle_count", "thermal_throttle/package_throttle_count"):
            p = cpu / name
            if p.exists():
                counters[str(p.relative_to(SYS))] = _int(p)
    if counters:
        data["_throttle_counters"] = counters
    return data


# ------------------------------------------------------------- SMART
DISK_RE = re.compile(r"^[a-zA-Z0-9/._-]+$")


def smart_info(device: str) -> SmartHealth:
    if not DISK_RE.match(device):
        return SmartHealth(device=device, error="invalid device")
    if not util.which("smartctl"):
        return SmartHealth(device=device, error="smartmontools is not installed")
    code, out, err = util.run(util.privileged_command(
        [HELPER, "smart-info", device]), timeout=45)
    text = out or err
    sh = SmartHealth(device=device)
    try:
        data = json.loads(text)
    except ValueError:
        sh.error = text.strip()[:400] or "smartctl returned no data"
        return sh
    sh.model = (data.get("model_name") or data.get("device", {}).get("name") or "").strip()
    passed = data.get("smart_status", {}).get("passed")
    sh.healthy = bool(passed) if passed is not None else None
    sh.temperature = (data.get("temperature", {}) or {}).get("current")
    sh.power_on_hours = (data.get("power_on_time", {}) or {}).get("hours")
    sh.percentage_used = (data.get("nvme_smart_health_information_log", {}) or {}).get("percentage_used")
    table = (data.get("ata_smart_attributes", {}) or {}).get("table", [])
    if isinstance(table, list):
        for item in table:
            if isinstance(item, dict):
                sh.attributes.append((str(item.get("id", "")), item.get("name", ""),
                                      (item.get("raw", {}) or {}).get("string", "")))
    return sh


# ------------------------------------------------------------- power
def power_profiles() -> list[PowerProfile]:
    if not util.which("powerprofilesctl"):
        return []
    code, out, _ = util.run(["powerprofilesctl", "list"], timeout=15)
    if code != 0:
        return []
    profiles = []
    current = current_power_profile()
    for line in out.splitlines():
        m = re.match(r"^\s*\*?\s*([a-z-]+):", line)
        if m:
            profiles.append(PowerProfile(m.group(1), m.group(1) == current))
    return profiles


def current_power_profile() -> str:
    if not util.which("powerprofilesctl"):
        return ""
    code, out, _ = util.run(["powerprofilesctl", "get"], timeout=10)
    return out.strip() if code == 0 else ""


def set_power_profile(name: str) -> tuple[int, str]:
    code, out, err = util.run(util.privileged_command(
        [HELPER, "power-profile", name]), timeout=45)
    return code, (out + err).strip()


def power_daemons() -> dict[str, str]:
    result = {}
    for unit in ("power-profiles-daemon", "tlp", "auto-cpufreq", "thermald", "tuned"):
        code, out, _ = util.run(["systemctl", "is-active", unit], timeout=6)
        result[unit] = out.strip() if out.strip() else ("inactive" if code else "unknown")
    return result


# ------------------------------------------------------------- network radios
def rfkill_state() -> list[dict]:
    out = []
    code, text, _ = util.run(["rfkill", "--json"], timeout=10)
    if code == 0:
        try:
            for item in json.loads(text).get("rfkilldevices", []):
                out.append({"id": item.get("index"), "name": item.get("name"),
                            "type": item.get("type"), "soft": item.get("soft") == "unblocked",
                            "hard": item.get("hard") == "unblocked"})
            return out
        except ValueError:
            pass
    for dev in sorted((SYS / "class/rfkill").glob("rfkill*")):
        out.append({"id": dev.name, "name": _read(dev / "name"), "type": _read(dev / "type"),
                    "soft": _read(dev / "soft") == "0", "hard": _read(dev / "hard") == "0"})
    return out


def wifi_devices() -> list[str]:
    from .system import network
    return [n.interface for n in network()
            if Path(f"/sys/class/net/{n.interface}/wireless").exists()]


def set_bluetooth_power(enabled: bool) -> tuple[int, str]:
    code, out, err = util.run(util.privileged_command(
        [HELPER, "bluetooth-power", "on" if enabled else "off"]), timeout=45)
    return code, (out + err).strip()


def bluetooth_powered() -> bool:
    if not util.which("bluetoothctl"):
        return False
    code, out, _ = util.run(["bluetoothctl", "show"], timeout=10)
    return code == 0 and "Powered: yes" in out
