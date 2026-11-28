# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""NetworkManager integration for Aureon Network Manager."""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import util
from .system import network as interfaces

HELPER = "/usr/libexec/aureon-helper"


def split_terse(line: str) -> list[str]:
    """Split one `nmcli -t` line; ':' and '\\' inside fields arrive escaped."""
    fields, cur, i = [], [], 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line):
            cur.append(line[i + 1])
            i += 2
            continue
        if ch == ":":
            fields.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    fields.append("".join(cur))
    return fields


@dataclass
class WifiNetwork:
    ssid: str
    signal: int
    security: str
    in_use: bool = False
    rate: str = ""


@dataclass
class Connection:
    name: str
    uuid: str
    kind: str
    device: str
    active: bool


def available() -> bool:
    return bool(util.which("nmcli"))


def status() -> dict:
    state = ""
    code, out, _ = util.run(["nmcli", "-t", "-f", "STATE", "general"], timeout=10)
    if code == 0 and ":" in out:
        state = out.split(":", 1)[1].strip()
    return {
        "state": state or "unknown",
        "connectivity": _general("CONNECTIVITY"),
        "wifi": _radio("wifi"),
        "wwan": _radio("wwan"),
        "interfaces": interfaces(),
    }


def _general(field: str) -> str:
    code, out, _ = util.run(["nmcli", "-t", "-f", field, "general"], timeout=10)
    return out.split(":", 1)[1].strip() if code == 0 and ":" in out else ""


def _radio(kind: str) -> bool:
    code, out, _ = util.run(["nmcli", "radio", kind], timeout=10)
    return out.strip() == "enabled" if code == 0 else False


def set_radio(kind: str, enabled: bool) -> tuple[int, str]:
    if kind not in ("wifi", "bluetooth", "wwan"):
        return 2, "unsupported radio"
    if kind == "bluetooth":
        code, out, err = util.run(util.privileged_command(
            [HELPER, "bluetooth-power", "on" if enabled else "off"]), timeout=30)
        return code, (out + err).strip()
    code, out, err = util.run(["nmcli", "radio", kind, "on" if enabled else "off"], timeout=30)
    return code, (out + err).strip()


def wifi_scan(rescan: bool = True) -> list[WifiNetwork]:
    args = ["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY,RATE", "device", "wifi", "list"]
    if rescan:
        args += ["--rescan", "yes"]
    code, out, err = util.run(args, timeout=30)
    if code != 0:
        return []
    seen = set()
    result = []
    for line in out.splitlines():
        parts = split_terse(line)
        if len(parts) < 5:
            continue
        in_use, ssid, signal, security, rate = parts[:5]
        ssid = ssid.strip()
        if not ssid or ssid in seen:
            continue
        seen.add(ssid)
        try:
            sig = int(signal)
        except ValueError:
            sig = 0
        result.append(WifiNetwork(ssid, sig, security or "Open", in_use.strip() == "*", rate))
    return sorted(result, key=lambda w: (-w.signal, w.ssid))


def connect_wifi(ssid: str, password: str = "") -> tuple[int, str]:
    if not ssid:
        return 2, "SSID is required"
    args = ["nmcli", "device", "wifi", "connect", ssid]
    if password:
        args += ["password", password]
    code, out, err = util.run(args, timeout=120)
    return code, (out + err).strip()


def connect_profile(name: str) -> tuple[int, str]:
    code, out, err = util.run(["nmcli", "connection", "up", "id", name], timeout=90)
    return code, (out + err).strip()


def disconnect() -> tuple[int, str]:
    code, out, _ = util.run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device", "status"], timeout=10)
    dev = ""
    for line in out.splitlines():
        p = split_terse(line)
        if len(p) >= 3 and p[1] in ("wifi", "ethernet") and p[2] == "connected":
            dev = p[0]
            break
    if not dev:
        return 2, "No active network device."
    code, out, err = util.run(["nmcli", "device", "disconnect", dev], timeout=60)
    return code, (out + err).strip()


def connections() -> list[Connection]:
    code, out, _ = util.run(["nmcli", "-t", "-f", "NAME,UUID,TYPE,DEVICE", "connection", "show"], timeout=15)
    if code != 0:
        return []
    result = []
    for line in out.splitlines():
        parts = split_terse(line)
        if len(parts) < 4:
            continue
        result.append(Connection(parts[0], parts[1], parts[2], parts[3], bool(parts[3])))
    return result


def ping(host: str = "1.1.1.1", count: int = 3) -> tuple[int, str]:
    if not re.match(r"^[A-Za-z0-9.:-]{1,253}$", host):
        return 2, "Invalid host"
    code, out, err = util.run(["ping", "-c", str(max(1, min(count, 10))), host], timeout=30)
    return code, (out + err).strip()


def dns_servers() -> list[str]:
    servers = []
    for line in util.read("/etc/resolv.conf").splitlines():
        if line.startswith("nameserver"):
            servers.append(line.split()[1])
    return servers


def restart() -> tuple[int, str]:
    code, out, err = util.run(util.privileged_command(
        [HELPER, "service-restart", "NetworkManager"]), timeout=90)
    return code, (out + err).strip()
