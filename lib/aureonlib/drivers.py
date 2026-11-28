# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""GPU driver detection and installation planning."""
from __future__ import annotations

from dataclasses import dataclass

from . import util
from .system import gpus, nvidia_smi

HELPER = "/usr/libexec/aureon-helper"

LICENSES = {
    "nvidia": (
        "NVIDIA proprietary driver",
        "Installing nvidia-driver requires accepting NVIDIA's proprietary license. "
        "The driver is downloaded from Debian non-free, not redistributed by Aureon. "
        "Secure Boot systems require enrolling a Machine Owner Key (MOK) or disabling "
        "Secure Boot. A reboot is required."
    ),
    "nvidia-open": (
        "NVIDIA open kernel modules + proprietary userspace",
        "Supported on Turing (RTX 20 series) and newer. The kernel modules are open "
        "source; the userspace driver remains proprietary under NVIDIA's license. "
        "A reboot is required."
    ),
    "cuda": (
        "NVIDIA CUDA Toolkit",
        "The CUDA toolkit is proprietary software governed by the NVIDIA CUDA EULA. "
        "It is a multi-gigabyte download intended for developers."
    ),
    "amd": (
        "AMD open-source graphics stack",
        "Aureon uses the in-kernel amdgpu driver and Mesa from Debian. No proprietary "
        "driver is required for desktop, Vulkan, or gaming use."
    ),
    "intel": (
        "Intel open-source graphics stack",
        "Aureon uses the in-kernel i915/xe driver and Mesa from Debian. No proprietary "
        "driver is required."
    ),
}


@dataclass
class DriverState:
    vendor: str
    model: str
    module: str
    status: str
    recommendation: str
    component: str = ""


def _pkg_installed(name: str) -> bool:
    code, _, _ = util.run(["dpkg-query", "-W", "-f=${Status}", name], timeout=10)
    return code == 0


def _nvidia_version() -> str:
    code, out, _ = util.run(["nvidia-smi", "--query-gpu=driver_version",
                             "--format=csv,noheader"], timeout=15)
    return out.strip().splitlines()[0] if code == 0 and out.strip() else ""


def detect() -> list[DriverState]:
    states: list[DriverState] = []
    for gpu in gpus():
        if gpu.vendor == "NVIDIA":
            version = _nvidia_version()
            if version or gpu.kernel_module == "nvidia":
                status = f"Proprietary NVIDIA driver active ({version or 'unknown version'})"
                rec = "No action needed. Use the NVIDIA Settings panel for PRIME and performance options."
                comp = "nvidia"
            elif gpu.kernel_module == "nouveau":
                status = "Open-source nouveau driver active"
                rec = ("Install the NVIDIA proprietary driver for full Vulkan, CUDA, and gaming "
                       "performance. Requires accepting the NVIDIA license and a reboot.")
                comp = "nvidia"
            else:
                status = "No kernel driver reported"
                rec = "Install the NVIDIA proprietary driver (nvidia-driver)."
                comp = "nvidia"
            states.append(DriverState("NVIDIA", gpu.model, gpu.kernel_module, status, rec, comp))
        elif gpu.vendor == "AMD":
            states.append(DriverState(
                "AMD", gpu.model, gpu.kernel_module or "amdgpu",
                "AMDGPU + Mesa (open source)",
                "No proprietary driver needed. Install mesa-vulkan-drivers and vulkan-tools "
                "for the best Vulkan experience.", "amd"))
        elif gpu.vendor == "Intel":
            states.append(DriverState(
                "Intel", gpu.model, gpu.kernel_module or "i915/xe",
                "Intel graphics + Mesa (open source)",
                "No proprietary driver needed. Ensure linux-firmware is current.", "intel"))
        else:
            states.append(DriverState(gpu.vendor, gpu.model, gpu.kernel_module,
                                      "Unknown", "Check lspci -nnk output.", ""))
    if not states:
        states.append(DriverState("Unknown", "No GPU detected",
                                  "", "No PCI display device found.",
                                  "Virtual machines should use virtio-gpu or VMware SVGA."))
    return states


def install(component: str) -> tuple[int, str]:
    if component not in ("nvidia", "nvidia-open", "cuda"):
        return 2, f"Unsupported driver component: {component}"
    code, out, err = util.run(
        util.privileged_command([HELPER, "driver-install", component]), timeout=7200)
    return code, (out + err).strip()


def license_text(component: str) -> tuple[str, str]:
    return LICENSES.get(component, ("Unknown component", ""))


def prime_status() -> str:
    """Return a short PRIME/offload summary when NVIDIA is present."""
    if not util.which("nvidia-smi"):
        return ""
    code, out, _ = util.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], timeout=15)
    if code != 0:
        return ""
    providers = ""
    if util.which("xrandr"):
        c, o, _ = util.run(["xrandr", "--listproviders"], timeout=10)
        if c == 0:
            providers = o.strip()
    return providers or out.strip()
