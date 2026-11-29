# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Small, dependency-free helpers shared by the Aureon tools."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "aureon"
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME", HOME / ".local/state")) / "aureon"
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", HOME / ".cache")) / "aureon"


def run(cmd, check: bool = False, timeout: int = 30, env=None, cwd=None):
    """Run a command and return (returncode, stdout, stderr).

    Missing binaries and timeouts are reported as normal failures instead of
    raising, because system probes routinely encounter absent tools.
    """
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=(timeout if timeout and timeout > 0 else None),
            env=env,
            cwd=cwd,
        )
        if check and proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or f"{cmd[0]} failed")
        return proc.returncode, proc.stdout, proc.stderr
    except FileNotFoundError:
        return 127, "", f"{cmd[0]}: command not found"
    except subprocess.TimeoutExpired:
        return 124, "", f"{cmd[0]}: timed out after {timeout}s"
    except OSError as exc:
        return 126, "", str(exc)


def which(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    # GUI sessions often lack /usr/sbin and /sbin in PATH; rfkill, smartctl,
    # ethtool and some firmware helpers live there.
    for base in ("/usr/sbin", "/sbin", "/usr/local/sbin"):
        cand = Path(base) / name
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand)
    return None


def read(path, default: str = "") -> str:
    try:
        return Path(path).read_text(errors="replace")
    except OSError:
        return default


def write(path, text: str, mode: int | None = None) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    if mode is not None:
        p.chmod(mode)


def human_bytes(value: float) -> str:
    units = ["B", "KiB", "MiB", "GiB", "TiB", "PiB"]
    n = float(value)
    for unit in units:
        if abs(n) < 1024 or unit == units[-1]:
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} PiB"


def apt_candidate(package: str) -> str:
    """Return the APT candidate version, or "" when unavailable.

    Do not search the whole policy text for "(none)": apt prints
    "Installed: (none)" for every package that is not installed yet, even when
    a perfectly good candidate exists. Parse the Candidate line instead.
    """
    code, out, _ = run(["apt-cache", "policy", package], timeout=15)
    if code != 0:
        return ""
    for line in out.splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() == "Candidate":
            candidate = value.strip()
            return "" if candidate in ("", "(none)") else candidate
    return ""


def is_root() -> bool:
    return os.geteuid() == 0


def is_live() -> bool:
    if Path("/run/live/medium").exists():
        return True
    try:
        return "boot=live" in Path("/proc/cmdline").read_text()
    except OSError:
        return False


def can_sudo_nopasswd() -> bool:
    if is_root():
        return True
    code, _, _ = run(["sudo", "-n", "true"], timeout=5)
    return code == 0


def privileged_command(args: list[str]) -> list[str]:
    """Return argv that runs *args* with administrator rights.

    The live ISO grants passwordless sudo to the live account, so sudo is used
    there. Installed systems go through polkit and the fixed Aureon helper.
    """
    if is_root():
        return list(args)
    if can_sudo_nopasswd():
        return ["sudo", "-n", *args]
    return ["pkexec", *args]


def run_privileged(args: list[str], timeout: int = 900):
    return run(privileged_command(args), timeout=timeout)


def config_path(*parts: str) -> Path:
    return CONFIG_DIR.joinpath(*parts)


def load_json(path, default=None):
    import json
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


def save_json(path, data) -> None:
    import json
    write(path, json.dumps(data, indent=2, sort_keys=True) + "\n")


def parse_os_release() -> dict[str, str]:
    data: dict[str, str] = {}
    for line in read("/etc/os-release").splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            data[k.strip()] = v.strip().strip('"')
    return data


def open_url(url: str) -> None:
    for opener in ("xdg-open", "kde-open6", "kde-open"):
        if which(opener):
            subprocess.Popen([opener, url], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            return
    print(url)


def launch_terminal(command: str) -> None:
    for term in ("konsole", "xterm"):
        if which(term):
            subprocess.Popen([term, "-e", "bash", "-lc", command])
            return


_FLATPAK_APPS: set[str] | None = None


def flatpak_apps() -> set[str]:
    """Return installed Flatpak app IDs, cached for the process lifetime."""
    global _FLATPAK_APPS
    if _FLATPAK_APPS is None:
        if not which("flatpak"):
            _FLATPAK_APPS = set()
        else:
            code, out, _ = run(["flatpak", "list", "--app", "--columns=application"], timeout=5)
            _FLATPAK_APPS = set(out.split()) if code == 0 else set()
    return _FLATPAK_APPS


def is_flatpak_installed(app_id: str) -> bool:
    return app_id in flatpak_apps()


def notify(title: str, body: str, icon: str = "aureon-mark") -> None:
    if which("notify-send"):
        run(["notify-send", "-a", "Aureon", "-i", icon, title, body], timeout=10)


def script_dir() -> Path:
    return Path(__file__).resolve().parent


def ensure_state_dirs() -> None:
    for d in (CONFIG_DIR, STATE_DIR, CACHE_DIR):
        d.mkdir(parents=True, exist_ok=True)
