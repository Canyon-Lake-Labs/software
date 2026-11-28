# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Hardware and operating-system inspection for Aureon."""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from . import util

try:
    import psutil  # type: ignore
except Exception:  # pragma: no cover - psutil is a hard dependency on the ISO
    psutil = None


@dataclass
class CpuInfo:
    model: str = "Unknown CPU"
    cores: int = 0
    threads: int = 0
    max_mhz: float = 0.0
    usage_percent: float = 0.0
    architecture: str = ""


@dataclass
class MemoryInfo:
    total: int = 0
    used: int = 0
    available: int = 0
    swap_total: int = 0
    swap_used: int = 0
    percent: float = 0.0


@dataclass
class GpuInfo:
    vendor: str = "Unknown"
    model: str = "Unknown GPU"
    driver: str = ""
    pci_id: str = ""
    kernel_module: str = ""
    is_discrete: bool = True


@dataclass
class DiskInfo:
    name: str
    model: str = ""
    size: int = 0
    fstype: str = ""
    mountpoint: str = ""
    rotational: bool = False
    used: int = 0
    free: int = 0


@dataclass
class NetworkInfo:
    interface: str = ""
    state: str = ""
    ipv4: str = ""
    ipv6: str = ""
    connection: str = ""
    mac: str = ""


@dataclass
class Temperature:
    label: str
    celsius: float
    high: float | None = None
    critical: float | None = None


def cpu_info() -> CpuInfo:
    model = "Unknown CPU"
    for line in util.read("/proc/cpuinfo").splitlines():
        if line.lower().startswith("model name"):
            model = line.split(":", 1)[1].strip()
            break
    cores = os.cpu_count() or 1
    threads = 0
    for line in util.read("/proc/cpuinfo").splitlines():
        if line.startswith("processor"):
            threads += 1
    max_mhz = 0.0
    for line in util.read("/proc/cpuinfo").splitlines():
        if line.lower().startswith("cpu mhz"):
            try:
                max_mhz = max(max_mhz, float(line.split(":", 1)[1]))
            except ValueError:
                pass
    usage = psutil.cpu_percent(interval=0.15) if psutil else 0.0
    physical = psutil.cpu_count(logical=False) if psutil else cores
    return CpuInfo(model=model, cores=physical or cores, threads=threads or cores,
                   max_mhz=max_mhz, usage_percent=usage, architecture=platform.machine())


def memory_info() -> MemoryInfo:
    if psutil:
        vm = psutil.virtual_memory()
        sw = psutil.swap_memory()
        return MemoryInfo(total=vm.total, used=vm.total - vm.available,
                          available=vm.available, percent=vm.percent,
                          swap_total=sw.total, swap_used=sw.used)
    total = available = 0
    for line in util.read("/proc/meminfo").splitlines():
        if line.startswith("MemTotal:"):
            total = int(line.split()[1]) * 1024
        elif line.startswith("MemAvailable:"):
            available = int(line.split()[1]) * 1024
    return MemoryInfo(total=total, used=total - available, available=available,
                      percent=round(100 * (total - available) / total, 1) if total else 0)


GPU_LINE = re.compile(r"^([0-9a-fA-F:.]+)\s+(VGA compatible controller|3D controller|Display controller)\s*(?:\[[0-9a-fA-F]{4}\])?:\s*(.+)$")


def gpus() -> list[GpuInfo]:
    out: list[GpuInfo] = []
    code, text, _ = util.run(["lspci", "-nnk"], timeout=15)
    if code != 0:
        return out
    # Split into per-device blocks so a GPU never inherits the driver of a
    # following audio or USB controller.
    blocks = re.split(r"(?m)(?=^[0-9a-fA-F]{2,}:[0-9a-fA-F]{2}\.[0-7]\s)", text)
    for block in blocks:
        lines = block.strip().splitlines()
        if not lines:
            continue
        m = GPU_LINE.match(lines[0].strip())
        if not m:
            continue
        raw = m.group(3)
        low = raw.lower()
        if "nvidia" in low:
            vendor = "NVIDIA"
        elif "amd" in low or "ati" in low or "advanced micro devices" in low:
            vendor = "AMD"
        elif "intel" in low:
            vendor = "Intel"
        else:
            vendor = "Unknown"
        model = re.sub(r"\s*\[[0-9a-fA-F]{4}:[0-9a-fA-F]{4}\].*$", "", raw)
        model = re.sub(r"\s*\(rev [^)]+\)$", "", model).strip()
        for prefix in ("NVIDIA Corporation ", "Advanced Micro Devices, Inc. [AMD/ATI] ",
                       "Advanced Micro Devices, Inc. [AMD] ", "Intel Corporation "):
            if model.startswith(prefix):
                model = model[len(prefix):]
        driver = ""
        for line in lines[1:]:
            if "Kernel driver in use:" in line:
                driver = line.split(":", 1)[1].strip()
                break
        g = GpuInfo(vendor=vendor, model=model, pci_id=m.group(1),
                    driver=driver, kernel_module=driver)
        if vendor == "Intel":
            g.is_discrete = False
        if vendor == "AMD" and any(x in model.lower() for x in
                                   ("renoir", "radeon graphics", "vega", "lucienne", "cezanne")):
            g.is_discrete = False
        out.append(g)
    return out


def nvidia_smi() -> dict:
    if not util.which("nvidia-smi"):
        return {}
    code, out, _ = util.run([
        "nvidia-smi", "--query-gpu=name,driver_version,memory.total,memory.used,temperature.gpu",
        "--format=csv,noheader,nounits"], timeout=20)
    if code != 0:
        return {}
    rows = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 5:
            rows.append({"name": parts[0], "driver": parts[1],
                         "memory_total_mb": parts[2], "memory_used_mb": parts[3],
                         "temperature_c": parts[4]})
    return {"gpus": rows, "raw": out.strip()}


def glx_renderer() -> str:
    if not util.which("glxinfo"):
        return ""
    code, out, _ = util.run(["glxinfo", "-B"], timeout=20)
    if code != 0:
        return ""
    for line in out.splitlines():
        if "OpenGL renderer string" in line:
            return line.split(":", 1)[1].strip()
    return ""


def disks() -> list[DiskInfo]:
    out: list[DiskInfo] = []
    code, text, _ = util.run(["lsblk", "-J", "-b", "-o",
                              "NAME,MODEL,SIZE,TYPE,FSTYPE,MOUNTPOINT,ROTA"], timeout=20)
    if code == 0:
        try:
            data = json.loads(text)
        except ValueError:
            data = {}
        for dev in data.get("blockdevices", []):
            for child in (dev.get("children") or [dev]):
                if child.get("type") not in ("part", "disk", "lvm", "crypt"):
                    continue
                mount = child.get("mountpoint")
                used = free = 0
                if mount and Path(mount).exists():
                    try:
                        u = shutil.disk_usage(mount)
                        used, free = u.used, u.free
                    except OSError:
                        pass
                out.append(DiskInfo(
                    name=child.get("name", ""),
                    model=(child.get("model") or dev.get("model") or "").strip(),
                    size=int(child.get("size") or 0),
                    fstype=child.get("fstype") or "",
                    mountpoint=mount or "",
                    rotational=bool(child.get("rota")),
                    used=used, free=free))
    return out


def network() -> list[NetworkInfo]:
    out: list[NetworkInfo] = []
    nm: dict[str, dict] = {}
    if util.which("nmcli"):
        code, text, _ = util.run(["nmcli", "-t", "-f",
                                  "NAME,TYPE,DEVICE,STATE", "connection", "show", "--active"],
                                 timeout=15)
        if code == 0:
            for line in text.splitlines():
                parts = line.split(":")
                if len(parts) >= 4:
                    nm[parts[2]] = {"connection": parts[0], "type": parts[1], "state": parts[3]}
    if psutil:
        for iface, addrs in psutil.net_if_addrs().items():
            if iface == "lo":
                continue
            ipv4 = ipv6 = mac = ""
            for a in addrs:
                if a.family.name == "AF_INET":
                    ipv4 = a.address
                elif a.family.name == "AF_INET6":
                    ipv6 = a.address.split("%")[0]
                elif a.family.name == "AF_PACKET":
                    mac = a.address
            info = nm.get(iface, {})
            out.append(NetworkInfo(interface=iface, state=info.get("state", "up"),
                                   ipv4=ipv4, ipv6=ipv6,
                                   connection=info.get("connection", ""), mac=mac))
    return out


def temperatures() -> list[Temperature]:
    out: list[Temperature] = []
    if psutil:
        try:
            for label, entries in psutil.sensors_temperatures().items():
                for e in entries:
                    out.append(Temperature(label=e.label or label,
                                           celsius=float(e.current),
                                           high=e.high, critical=e.critical))
        except Exception:
            pass
    if not out:
        for zone in sorted(Path("/sys/class/thermal").glob("thermal_zone*")):
            try:
                temp = int(util.read(zone / "temp").strip()) / 1000.0
                out.append(Temperature(label=util.read(zone / "type").strip() or zone.name,
                                       celsius=temp))
            except ValueError:
                continue
    return out


def kernel() -> dict:
    return {
        "release": platform.release(),
        "version": util.read("/proc/version").strip(),
        "architecture": platform.machine(),
        "cmdline": util.read("/proc/cmdline").strip(),
    }


def uptime() -> float:
    if psutil:
        import time
        return time.time() - psutil.boot_time()
    try:
        return float(util.read("/proc/uptime").split()[0])
    except (ValueError, IndexError):
        return 0.0


def os_info() -> dict:
    data = util.parse_os_release()
    return {
        "name": data.get("NAME", "Aureon Linux"),
        "version": data.get("VERSION", ""),
        "id": data.get("ID", "aureon"),
        "codename": data.get("VERSION_CODENAME", ""),
        "pretty": data.get("PRETTY_NAME", "Aureon Linux"),
    }


def services() -> list[dict]:
    out = []
    code, text, _ = util.run(["systemctl", "list-units", "--type=service", "--all",
                              "--no-legend", "--no-pager", "--plain"], timeout=20)
    if code != 0:
        return out
    for line in text.splitlines():
        parts = line.split(None, 4)
        if len(parts) < 4:
            continue
        unit = parts[0]
        if not unit.endswith(".service"):
            continue
        out.append({"unit": unit, "load": parts[1], "active": parts[2],
                    "sub": parts[3], "description": parts[4] if len(parts) > 4 else ""})
    return out


def service_enabled(unit: str) -> bool:
    code, out, _ = util.run(["systemctl", "is-enabled", unit], timeout=10)
    return code == 0 and out.strip() in ("enabled", "static", "generated")


def startup_apps() -> list[dict]:
    apps: list[dict] = []
    seen: set[str] = set()
    for base in (Path.home() / ".config/autostart", Path("/etc/xdg/autostart")):
        if not base.exists():
            continue
        for path in sorted(base.glob("*.desktop")):
            text = util.read(path)
            fields: dict[str, str] = {}
            for line in text.splitlines():
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    fields[k.strip()] = v.strip()
            if fields.get("Type") != "Application" or not fields.get("Exec"):
                continue
            key = fields.get("Name", path.stem)
            if key in seen:
                continue
            seen.add(key)
            user_override = Path.home() / ".config/autostart" / path.name
            hidden = fields.get("Hidden", "false").lower() == "true"
            apps.append({"name": key, "exec": fields.get("Exec", ""),
                         "file": str(user_override if user_override.exists() else path),
                         "enabled": not hidden,
                         "system": str(path).startswith("/etc/"),
                         "comment": fields.get("Comment", "")})
    return apps


def set_startup_enabled(entry: dict, enabled: bool) -> None:
    src = Path(entry["file"])
    override = Path.home() / ".config/autostart" / src.name
    text = util.read(src)
    import re as _re
    if _re.search(r"^Hidden=", text, _re.M):
        text = _re.sub(r"^Hidden=.*$", f"Hidden={'false' if enabled else 'true'}", text, flags=_re.M)
    else:
        text += f"\nHidden={'false' if enabled else 'true'}\n"
    util.write(override, text)
    override.chmod(0o644)


def summary() -> dict:
    cpu = cpu_info()
    mem = memory_info()
    g = gpus()
    return {
        "os": os_info(), "kernel": kernel(), "cpu": cpu, "memory": mem,
        "gpus": g, "disks": disks(), "network": network(),
        "uptime": uptime(), "nvidia": nvidia_smi(), "renderer": glx_renderer(),
        "temperatures": temperatures(),
    }
