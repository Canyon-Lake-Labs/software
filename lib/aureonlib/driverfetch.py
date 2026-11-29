# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Hardware-driven firmware and driver planning for Aureon Driver Fetcher.

Detection reads lspci/lsusb/sysfs/rfkill/lsmod/dmesg/dpkg/apt-cache. Planning
maps what was found to Debian (trixie) packages. Installation goes only through
``/usr/libexec/aureon-helper apt-install`` with allow-listed package names.
Proprietary NVIDIA drivers are never selected automatically.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import util

HELPER = "/usr/libexec/aureon-helper"
PKG_RE = re.compile(r"^[a-z0-9][a-z0-9+.-]{1,80}$")  # same rule as aureon-helper

NVIDIA_WARNING = (
    "Proprietary NVIDIA driver (Debian non-free). Installing it means accepting "
    "NVIDIA's license; Aureon does not redistribute it. Secure Boot needs a "
    "Machine Owner Key (MOK) enrolment or Secure Boot disabled, DKMS builds a "
    "kernel module, and a reboot is required. The open-source nouveau/NVK stack "
    "above works without it."
)
B43_WARNING = (
    "firmware-b43-installer (Debian contrib) downloads Broadcom's proprietary "
    "firmware from the internet while installing. Only needed for old b43-class "
    "chips; newer Broadcom Wi-Fi uses firmware-brcm80211."
)

# category labels
FW, CPU, GPU, SOUND, BT, PROP = "firmware", "microcode", "graphics", "sound", "bluetooth", "proprietary"

# Every package the tool may ever install. install() refuses anything else.
CATALOG: dict[str, str] = {
    "firmware-iwlwifi": FW, "firmware-realtek": FW, "firmware-atheros": FW,
    "firmware-ath9k-htc": FW, "firmware-brcm80211": FW, "firmware-b43-installer": FW,
    "firmware-mediatek": FW, "firmware-bnx2x": FW, "firmware-netxen": FW,
    "firmware-qlogic": FW, "firmware-cavium": FW, "firmware-netronome": FW,
    "firmware-myricom": FW, "firmware-intel-misc": BT,
    "intel-microcode": CPU, "amd64-microcode": CPU,
    "firmware-amd-graphics": GPU, "firmware-intel-graphics": GPU,
    "firmware-nvidia-graphics": GPU, "mesa-vulkan-drivers": GPU,
    "mesa-utils": GPU, "vulkan-tools": GPU,
    "firmware-sof-signed": SOUND, "firmware-intel-sound": SOUND,
    "nvidia-driver": PROP,
}
OPT_IN = {"nvidia-driver": NVIDIA_WARNING, "firmware-b43-installer": B43_WARNING}

# Driver-module -> package, for Ethernet/storage-class firmware.
MODULE_PACKAGES = {
    "bnx2x": "firmware-bnx2x", "netxen_nic": "firmware-netxen",
    "qlcnic": "firmware-qlogic", "qla2xxx": "firmware-qlogic", "qed": "firmware-qlogic",
    "qede": "firmware-qlogic", "qlge": "firmware-qlogic",
    "liquidio": "firmware-cavium", "nitrox": "firmware-cavium",
    "nfp": "firmware-netronome", "myri10ge": "firmware-myricom",
}
# Firmware path prefix (from dmesg) -> package.
FIRMWARE_PATHS = [
    ("iwlwifi-", "firmware-iwlwifi"), ("rtl_nic/", "firmware-realtek"),
    ("rtlwifi/", "firmware-realtek"), ("rtw88/", "firmware-realtek"),
    ("rtw89/", "firmware-realtek"), ("rtl_bt/", "firmware-realtek"),
    ("ath9k_htc/", "firmware-ath9k-htc"), ("htc_9271", "firmware-ath9k-htc"),
    ("htc_7010", "firmware-ath9k-htc"), ("ath10k/", "firmware-atheros"),
    ("ath11k/", "firmware-atheros"), ("ath12k/", "firmware-atheros"),
    ("ar3k/", "firmware-atheros"), ("qca/", "firmware-atheros"),
    ("brcm/", "firmware-brcm80211"), ("mediatek/", "firmware-mediatek"),
    ("mt76", "firmware-mediatek"), ("amdgpu/", "firmware-amd-graphics"),
    ("radeon/", "firmware-amd-graphics"), ("i915/", "firmware-intel-graphics"),
    ("xe/", "firmware-intel-graphics"), ("nvidia/", "firmware-nvidia-graphics"),
    ("bnx2x/", "firmware-bnx2x"), ("netronome/", "firmware-netronome"),
    ("phanfw", "firmware-netxen"), ("ql2", "firmware-qlogic"), ("qlogic/", "firmware-qlogic"),
    ("intel-ucode/", "intel-microcode"), ("amd-ucode/", "amd64-microcode"),
    ("intel/ibt-", "firmware-intel-misc"), ("intel/sof", "firmware-sof-signed"),
]
FW_MISSING_RES = [
    re.compile(r"Direct firmware load for (\S+) failed"),
    re.compile(r"firmware: failed to load (\S+)"),
    re.compile(r"[Ff]ailed to load firmware \"?([^\s\"]+)"),
    re.compile(r"[Ff]irmware file \"?([^\s\"]+?)\"? not found"),
]
VM_PCI_VENDORS = {"1234", "15ad", "1af4", "80ee", "1b36", "1414"}
WIFI_RE = re.compile(r"wlan|wi-?fi|802\.11|wireless (lan|adapter|network|nic)", re.I)
KEYWORDS_NET = re.compile(WIFI_RE.pattern + r"|bluetooth|ethernet|gbe|\blan\b|rtl8", re.I)
ATH9K_HTC_IDS = {("0cf3", "9271"), ("0cf3", "7015"), ("0cf3", "7010"), ("0cf3", "1006"),
                 ("0cf3", "b002"), ("1668", "1200"), ("13d3", "3327")}


# ---------------------------------------------------------------- data model
@dataclass
class PciDevice:
    slot: str
    class_name: str
    class_id: str
    vendor: str
    device: str
    description: str
    driver: str = ""
    modules: list[str] = field(default_factory=list)


@dataclass
class UsbDevice:
    vendor: str
    product: str
    description: str


@dataclass
class NetIface:
    name: str
    wireless: bool
    driver: str
    state: str


@dataclass
class Probe:
    status: str  # ok | empty | unavailable
    detail: str = ""


@dataclass
class MissingFirmware:
    path: str
    package: str  # "" when no catalog package is known
    line: str


@dataclass
class Hardware:
    pci: list[PciDevice] = field(default_factory=list)
    usb: list[UsbDevice] = field(default_factory=list)
    net: list[NetIface] = field(default_factory=list)
    rfkill: list[str] = field(default_factory=list)
    modules: set[str] = field(default_factory=set)
    missing_fw: list[MissingFirmware] = field(default_factory=list)
    cpu_vendor: str = ""
    cpu_model: str = ""
    is_vm: bool = False
    probes: dict[str, Probe] = field(default_factory=dict)

    def pci_class(self, *prefixes: str) -> list[PciDevice]:
        return [d for d in self.pci if d.class_id.startswith(prefixes)]

    def all_modules(self) -> set[str]:
        mods = set(self.modules)
        for d in self.pci:
            mods.update(d.modules)
            if d.driver:
                mods.add(d.driver)
        return mods


@dataclass
class PlanItem:
    package: str
    category: str
    reasons: list[str]
    installed: bool = False
    available: bool = False
    candidate: str = ""
    recommended: bool = True
    opt_in: bool = False
    warning: str = ""

    @property
    def status(self) -> str:
        if self.installed:
            return "installed"
        return "available" if self.available else "not in apt sources"

    @property
    def default_selected(self) -> bool:
        return self.recommended and not self.opt_in and self.available and not self.installed

    @property
    def installable(self) -> bool:
        return self.available and not self.installed


@dataclass
class Gap:
    summary: str
    detail: str
    package: str = ""


@dataclass
class Plan:
    hardware: Hardware
    items: list[PlanItem] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def default_selection(self) -> list[str]:
        return [i.package for i in self.items if i.default_selected]

    def item(self, package: str) -> PlanItem | None:
        return next((i for i in self.items if i.package == package), None)

    def details(self) -> str:
        lines = []
        for it in self.items:
            lines.append(f"{it.package} [{it.category}] — {it.status}"
                         + (f" (candidate {it.candidate})" if it.candidate else ""))
            lines += [f"  • {r}" for r in it.reasons]
            if it.warning:
                lines.append(f"  ! {it.warning}")
        for g in self.gaps:
            lines.append(f"GAP: {g.summary} — {g.detail}")
        lines += [f"NOTE: {n}" for n in self.notes]
        return "\n".join(lines)


# ----------------------------------------------------------------- detection
_PCI_HEAD = re.compile(
    r"^(?P<slot>\S+)\s+(?P<cls>.+?)\s+\[(?P<cid>[0-9a-f]{4})\]:\s+(?P<desc>.*?)\s+"
    r"\[(?P<ven>[0-9a-f]{4}):(?P<dev>[0-9a-f]{4})\]")


def parse_lspci(text: str) -> list[PciDevice]:
    devices: list[PciDevice] = []
    cur: PciDevice | None = None
    for line in text.splitlines():
        if line and not line[0].isspace():
            m = _PCI_HEAD.match(line)
            cur = PciDevice(m["slot"], m["cls"], m["cid"], m["ven"], m["dev"], m["desc"]) if m else None
            if cur:
                devices.append(cur)
        elif cur:
            key, _, val = line.strip().partition(":")
            if key == "Kernel driver in use":
                cur.driver = val.strip()
            elif key == "Kernel modules":
                cur.modules = [x.strip() for x in val.split(",") if x.strip()]
    return devices


def parse_lsusb(text: str) -> list[UsbDevice]:
    out = []
    for m in re.finditer(r"^Bus \d+ Device \d+: ID ([0-9a-f]{4}):([0-9a-f]{4})\s*(.*)$", text, re.M):
        out.append(UsbDevice(m[1], m[2], m[3].strip()))
    return out


def parse_lsmod(text: str) -> set[str]:
    return {ln.split()[0] for ln in text.splitlines()[1:] if ln.strip()}


def parse_rfkill(text: str) -> list[str]:
    entries, cur = [], ""
    for line in text.splitlines():
        if line and not line[0].isspace():
            cur = line.strip()
            entries.append(cur)
        elif cur and ("blocked" in line):
            entries[-1] += " | " + line.strip()
    return entries


def firmware_package(path: str) -> str:
    base = path.lstrip("/").removeprefix("lib/firmware/")
    for prefix, pkg in FIRMWARE_PATHS:
        if base.startswith(prefix):
            return pkg
    return ""


def parse_dmesg_firmware(text: str) -> list[MissingFirmware]:
    seen: dict[str, MissingFirmware] = {}
    for line in text.splitlines():
        for rx in FW_MISSING_RES:
            m = rx.search(line)
            if m and m[1] not in seen:
                seen[m[1]] = MissingFirmware(m[1], firmware_package(m[1]), line.strip())
                break
    return list(seen.values())


def _read_net(root: Path) -> list[NetIface]:
    out = []
    try:
        names = sorted(p.name for p in root.iterdir())
    except OSError:
        return out
    for name in names:
        d = root / name
        driver = ""
        link = d / "device" / "driver"
        if link.exists():
            driver = link.resolve().name
        state = util.read(d / "operstate").strip()
        out.append(NetIface(name, (d / "wireless").exists() or (d / "phy80211").exists(),
                            driver, state))
    return out


def detect(runner=None, net_root: str | Path = "/sys/class/net",
           cpuinfo: str | Path = "/proc/cpuinfo") -> Hardware:
    """Probe the machine. Each probe records whether it was actually exposed."""
    run = runner or util.run
    hw = Hardware()

    def probe(name: str, cmd: list[str], timeout: int = 20):
        code, out, err = run(cmd, timeout=timeout)
        if code != 0:
            hw.probes[name] = Probe("unavailable", (err or out).strip() or f"{cmd[0]} exit {code}")
            return ""
        return out

    out = probe("pci", ["lspci", "-nnk"])
    if "pci" not in hw.probes:
        hw.pci = parse_lspci(out)
        hw.probes["pci"] = Probe("ok" if hw.pci else "empty",
                                 "" if hw.pci else "lspci reported no PCI devices (not exposed, e.g. some VMs/SoCs)")
    out = probe("usb", ["lsusb"])
    if "usb" not in hw.probes:
        hw.usb = parse_lsusb(out)
        hw.probes["usb"] = Probe("ok" if hw.usb else "empty",
                                 "" if hw.usb else "lsusb reported no USB devices")
    hw.net = _read_net(Path(net_root))
    hw.probes["net"] = Probe("ok" if hw.net else "empty",
                             "" if hw.net else f"{net_root} lists no interfaces")
    out = probe("rfkill", ["rfkill", "list"])
    if "rfkill" not in hw.probes:
        hw.rfkill = parse_rfkill(out)
        hw.probes["rfkill"] = Probe("ok" if hw.rfkill else "empty",
                                    "" if hw.rfkill else "no rfkill switches exposed (no Wi-Fi/Bluetooth radio switch)")
    out = probe("lsmod", ["lsmod"])
    if "lsmod" not in hw.probes:
        hw.modules = parse_lsmod(out)
        hw.probes["lsmod"] = Probe("ok")
    out = probe("dmesg", ["dmesg"])
    if "dmesg" not in hw.probes:
        hw.missing_fw = parse_dmesg_firmware(out)
        hw.probes["dmesg"] = Probe("ok", "" if out.strip() else "kernel log is empty")
    elif "ermitted" in hw.probes["dmesg"].detail or "restrict" in hw.probes["dmesg"].detail:
        hw.probes["dmesg"].detail += " (kernel log restricted for non-root; missing-firmware lines not readable)"
    cpu = util.read(cpuinfo)
    m = re.search(r"^vendor_id\s*:\s*(\S+)", cpu, re.M)
    hw.cpu_vendor = m[1] if m else ""
    m = re.search(r"^model name\s*:\s*(.+)$", cpu, re.M)
    hw.cpu_model = m[1].strip() if m else ""
    hw.is_vm = bool(re.search(r"^flags\s*:.*\bhypervisor\b", cpu, re.M)) or \
        any(d.vendor in VM_PCI_VENDORS for d in hw.pci)
    return hw


def package_state(packages: list[str], runner=None) -> tuple[set[str], dict[str, str]]:
    """Return (installed packages, {package: apt candidate or ''})."""
    run = runner or util.run
    installed: set[str] = set()
    candidates = {p: "" for p in packages}
    if not packages:
        return installed, candidates
    code, out, _ = run(["dpkg-query", "-W", "-f=${Package}\t${Status}\n", *packages], timeout=20)
    for line in out.splitlines():
        name, _, status = line.partition("\t")
        if status.strip().endswith("install ok installed"):
            installed.add(name)
    code, out, _ = run(["apt-cache", "policy", *packages], timeout=30)
    cur = ""
    for line in out.splitlines():
        if line and not line[0].isspace() and line.rstrip().endswith(":"):
            cur = line.rstrip()[:-1]
        elif cur and line.strip().startswith("Candidate:"):
            val = line.split(":", 1)[1].strip()
            candidates[cur] = "" if val == "(none)" else val
    return installed, candidates


# ------------------------------------------------------------------ planning
class _Builder:
    def __init__(self):
        self.reasons: dict[str, list[str]] = {}
        self.not_recommended: dict[str, str] = {}

    def add(self, pkg: str, reason: str, recommended: bool = True):
        assert pkg in CATALOG, pkg
        lst = self.reasons.setdefault(pkg, [])
        if reason not in lst:
            lst.append(reason)
        if not recommended:
            self.not_recommended[pkg] = reason


def _name(d) -> str:
    return getattr(d, "description", "") or "device"


def _usb_matches(u: UsbDevice, vendor: str) -> bool:
    return u.vendor == vendor and bool(KEYWORDS_NET.search(u.description))


def _is_bt(u: UsbDevice) -> bool:
    return "bluetooth" in u.description.lower()


def _rules(hw: Hardware, b: _Builder):
    mods = hw.all_modules()
    nics = hw.pci_class("02")
    wifi_pci = [d for d in nics if d.class_id in ("0280", "0282")]
    # --- Intel Wi-Fi / Bluetooth
    for d in nics:
        if d.vendor == "8086" and d.class_id in ("0280", "0282"):
            b.add("firmware-iwlwifi", f"Intel Wi-Fi: {d.description} [{d.slot}]")
        elif d.vendor == "10ec":
            b.add("firmware-realtek", f"Realtek network: {d.description} [{d.slot}]")
        elif d.vendor == "168c":
            b.add("firmware-atheros", f"Atheros/Qualcomm Wi-Fi: {d.description} [{d.slot}]")
        elif d.vendor == "14c3":
            b.add("firmware-mediatek", f"MediaTek network: {d.description} [{d.slot}]")
        elif d.vendor == "14e4" and d.class_id in ("0280", "0282"):
            bmods = set(d.modules) | ({d.driver} if d.driver else set())
            if bmods & {"b43", "b43legacy"} and not bmods & {"brcmsmac", "brcmfmac"}:
                b.add("firmware-b43-installer",
                      f"Broadcom Wi-Fi {d.description} [{d.slot}] is only supported by the b43 driver",
                      recommended=False)
            else:
                b.add("firmware-brcm80211", f"Broadcom Wi-Fi: {d.description} [{d.slot}]")
    for u in hw.usb:
        if u.vendor == "8087" and WIFI_RE.search(u.description):
            b.add("firmware-iwlwifi", f"Intel USB wireless: {u.description}")
        if u.vendor == "8087" and _is_bt(u):
            b.add("firmware-intel-misc", f"Intel Bluetooth: {u.description}")
        if _usb_matches(u, "0bda"):
            b.add("firmware-realtek", f"Realtek USB device: {u.description}")
        if _usb_matches(u, "0e8d"):
            b.add("firmware-mediatek", f"MediaTek USB device: {u.description}")
        if u.vendor == "0cf3" and KEYWORDS_NET.search(u.description):
            b.add("firmware-atheros", f"Atheros USB device: {u.description}")
        if (u.vendor, u.product) in ATH9K_HTC_IDS or "ath9k_htc" in mods:
            if (u.vendor, u.product) in ATH9K_HTC_IDS:
                b.add("firmware-ath9k-htc", f"Atheros AR9271-class USB Wi-Fi: {u.description}")
        if u.vendor == "14e4" and _is_bt(u):
            b.add("firmware-brcm80211", f"Broadcom Bluetooth: {u.description}")
    if "ath9k_htc" in mods:
        b.add("firmware-ath9k-htc", "ath9k_htc kernel module is loaded")
    # --- Ethernet/storage-class firmware, by the driver the kernel bound
    for mod, pkg in MODULE_PACKAGES.items():
        if mod in mods:
            hit = [d for d in hw.pci if mod in d.modules or d.driver == mod]
            what = f"{hit[0].description} [{hit[0].slot}]" if hit else "module loaded"
            b.add(pkg, f"Kernel driver {mod}: {what}")
    # --- CPU microcode
    note = " (virtual machine: the host controls microcode)" if hw.is_vm else ""
    if hw.cpu_vendor == "GenuineIntel":
        b.add("intel-microcode", f"Intel CPU: {hw.cpu_model or 'unknown model'}{note}", not hw.is_vm)
    elif hw.cpu_vendor == "AuthenticAMD":
        b.add("amd64-microcode", f"AMD CPU: {hw.cpu_model or 'unknown model'}{note}", not hw.is_vm)
    # --- GPUs (open stack only)
    for d in hw.pci_class("0300", "0302", "0380"):
        if d.vendor in VM_PCI_VENDORS:
            continue
        stack = [("mesa-vulkan-drivers", "Vulkan drivers"), ("mesa-utils", "OpenGL tools"),
                 ("vulkan-tools", "Vulkan tools")]
        if d.vendor == "1002":
            b.add("firmware-amd-graphics", f"AMD GPU firmware: {d.description} [{d.slot}]")
        elif d.vendor == "8086":
            b.add("firmware-intel-graphics", f"Intel GPU firmware: {d.description} [{d.slot}]")
        elif d.vendor == "10de":
            b.add("firmware-nvidia-graphics", f"NVIDIA GPU firmware for the open nouveau driver: {d.description} [{d.slot}]")
            b.add("nvidia-driver", f"NVIDIA GPU present: {d.description} [{d.slot}] (optional proprietary driver)",
                  recommended=False)
        else:
            continue
        if d.vendor in ("1002", "8086", "10de"):
            for pkg, what in stack:
                b.add(pkg, f"Open-source {what} for {d.description} [{d.slot}]")
    # --- Sound
    for d in hw.pci_class("0401", "0403"):
        if d.vendor == "8086" and (any(m.startswith("snd_sof") or m.startswith("snd_soc") for m in mods)
                                   or "sof" in d.description.lower()
                                   or any(m.startswith("snd_sof") for m in d.modules)):
            b.add("firmware-sof-signed", f"Intel audio using Sound Open Firmware: {d.description} [{d.slot}]")
            b.add("firmware-intel-sound", f"Intel audio DSP firmware: {d.description} [{d.slot}]")
    # --- Bluetooth on other vendors (USB)
    for u in hw.usb:
        if _is_bt(u):
            if u.vendor == "0bda":
                b.add("firmware-realtek", f"Realtek Bluetooth: {u.description}")
            elif u.vendor == "0cf3":
                b.add("firmware-atheros", f"Atheros Bluetooth: {u.description}")
            elif u.vendor == "0e8d":
                b.add("firmware-mediatek", f"MediaTek Bluetooth: {u.description}")
    # --- dmesg-reported gaps
    for mf in hw.missing_fw:
        if mf.package:
            b.add(mf.package, f"Kernel log reports missing firmware {mf.path}")


def _gaps(hw: Hardware, plan_pkgs: dict[str, PlanItem]) -> list[Gap]:
    gaps: list[Gap] = []
    for mf in hw.missing_fw:
        item = plan_pkgs.get(mf.package)
        if mf.package and item and item.installed:
            detail = f"{mf.package} is installed; this file may be optional or newer than the package."
        elif mf.package:
            detail = f"Provided by {mf.package}."
        else:
            detail = "No package in the Aureon catalog provides this file."
        gaps.append(Gap(f"Kernel could not load {mf.path}", detail, mf.package))
    wireless_hw = [d for d in hw.pci_class("0280", "0282")] + \
                  [u for u in hw.usb if WIFI_RE.search(u.description) and not _is_bt(u)]
    if wireless_hw and not any(n.wireless for n in hw.net):
        gaps.append(Gap("Wi-Fi hardware present but no wireless interface",
                        f"{_name(wireless_hw[0])} is detected, yet /sys/class/net has no wireless "
                        "interface; Wi-Fi firmware or a driver is probably missing."))
    return gaps


def build_plan(hw: Hardware, installed: set[str] | None = None,
               candidates: dict[str, str] | None = None) -> Plan:
    """Pure function: map detected hardware plus package state to a Plan."""
    b = _Builder()
    _rules(hw, b)
    installed = installed or set()
    candidates = candidates or {}
    plan = Plan(hw)
    for pkg in sorted(b.reasons, key=lambda p: (CATALOG[p] == PROP, CATALOG[p], p)):
        cand = candidates.get(pkg, "")
        plan.items.append(PlanItem(
            package=pkg, category=CATALOG[pkg], reasons=b.reasons[pkg],
            installed=pkg in installed, available=bool(cand) or pkg in installed,
            candidate=cand, recommended=pkg not in b.not_recommended and pkg not in OPT_IN,
            opt_in=pkg in OPT_IN, warning=OPT_IN.get(pkg, "")))
        if pkg in b.not_recommended and pkg not in OPT_IN:
            plan.items[-1].reasons.append("Not selected by default: " + b.not_recommended[pkg])
    plan.gaps = _gaps(hw, {i.package: i for i in plan.items})
    if not plan.items:
        plan.notes.append("No hardware that needs a catalog driver or firmware package was exposed.")
    if hw.is_vm:
        plan.notes.append("Running in a virtual machine: physical Wi-Fi, GPU and microcode "
                          "packages only matter on real hardware.")
    for name, pr in hw.probes.items():
        if pr.status != "ok" and pr.detail:
            plan.notes.append(f"{name}: {pr.detail}")
    if any(i.package == "nvidia-driver" for i in plan.items):
        plan.notes.append("NVIDIA proprietary driver is an explicit opt-in and is never selected automatically.")
    return plan


def plan(runner=None, hw: Hardware | None = None, **detect_kw) -> Plan:
    """Detect hardware (unless *hw* is given), query dpkg/apt, return a Plan."""
    hw = hw or detect(runner, **detect_kw)
    # Query every catalog package a rule could produce, only for packages we need.
    b = _Builder()
    _rules(hw, b)
    installed, cands = package_state(sorted(b.reasons), runner)
    return build_plan(hw, installed, cands)


# ------------------------------------------------------------------- install
def validate_package(name: str) -> str:
    if not isinstance(name, str) or not PKG_RE.match(name):
        raise ValueError(f"invalid package name: {name!r}")
    if name not in CATALOG:
        raise ValueError(f"package not in the Aureon driver catalog: {name!r}")
    return name


def install_command(packages: list[str]) -> list[str]:
    pkgs = [validate_package(p) for p in packages]
    if not pkgs:
        raise ValueError("no packages selected")
    return util.privileged_command([HELPER, "apt-install", *dict.fromkeys(pkgs)])


def update_command() -> list[str]:
    return util.privileged_command([HELPER, "apt-update"])


def run_command(cmd: list[str], on_line=None) -> tuple[int, str]:
    """Run a fixed argv (never a shell), streaming merged output."""
    lines: list[str] = []
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors="replace")
    except OSError as exc:
        return 127, str(exc)
    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.rstrip("\n")
        lines.append(line)
        if on_line:
            on_line(line)
    return proc.wait(), "\n".join(lines)


def install(plan_: Plan, selected: list[str] | None = None, accept_licenses: bool = False,
            on_line=None, runner=None) -> tuple[int, str]:
    """Install the selected plan items through aureon-helper apt-install."""
    chosen = plan_.default_selection() if selected is None else list(selected)
    items = []
    for pkg in chosen:
        validate_package(pkg)
        it = plan_.item(pkg)
        if it is None:
            raise ValueError(f"{pkg} is not part of this plan")
        if it.opt_in and not accept_licenses:
            raise ValueError(f"{pkg} requires explicit license acceptance")
        if it.installable:
            items.append(pkg)
    if not items:
        return 0, "Nothing to install: every selected package is already installed or unavailable."
    return (runner or run_command)(install_command(items), on_line)


def update_lists(on_line=None, runner=None) -> tuple[int, str]:
    return (runner or run_command)(update_command(), on_line)
