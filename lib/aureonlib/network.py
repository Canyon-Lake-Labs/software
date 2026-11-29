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
    if code == 0:
        text = out.strip()
        # Single-field terse output is sometimes just "connected" with no
        # separator; multi-field output is "STATE:connected".
        state = text.split(":", 1)[1].strip() if ":" in text else text
    return {
        "state": state or "unknown",
        "connectivity": _general("CONNECTIVITY"),
        "wifi": _radio("wifi"),
        "wwan": _radio("wwan"),
        "interfaces": interfaces(),
    }


def _general(field: str) -> str:
    code, out, _ = util.run(["nmcli", "-t", "-f", field, "general"], timeout=10)
    if code != 0:
        return ""
    text = out.strip()
    return text.split(":", 1)[1].strip() if ":" in text else text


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
        # NetworkManager rejects a rescan if one just happened. Fall back to
        # the cached scan rather than telling the user there are no networks.
        code, out, _ = util.run(args + ["--rescan", "yes"], timeout=30)
        if code != 0:
            code, out, _ = util.run(args, timeout=30)
    else:
        code, out, _ = util.run(args, timeout=30)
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


def repair_wifi() -> tuple[int, str]:
    """Explicitly clear a soft rfkill block and ask NetworkManager to enable Wi-Fi."""
    code, out, err = util.run_privileged([HELPER, "wifi-repair"], timeout=60)
    return code, (out + err).strip() or "Wi-Fi repair completed."


def restart() -> tuple[int, str]:
    code, out, err = util.run(util.privileged_command(
        [HELPER, "service-restart", "NetworkManager"]), timeout=90)
    return code, (out + err).strip()


def device_states() -> list[dict]:
    code, out, _ = util.run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status"], timeout=10)
    if code != 0:
        return []
    result = []
    for line in out.splitlines():
        fields = split_terse(line)
        if len(fields) >= 4:
            result.append({"device": fields[0], "type": fields[1],
                           "state": fields[2], "connection": fields[3]})
    return result


def service_state() -> dict[str, str]:
    result = {}
    for unit in ("NetworkManager", "wpa_supplicant", "systemd-resolved"):
        code, out, _ = util.run(["systemctl", "is-active", unit], timeout=5)
        result[unit] = out.strip() if code == 0 else "inactive"
    return result


def rfkill_state() -> list[dict]:
    code, out, _ = util.run(["rfkill", "--json"], timeout=10)
    if code == 0:
        try:
            import json
            data = json.loads(out)
            entries = data.get("rfkilldevices", data) if isinstance(data, dict) else data
            if isinstance(entries, list):
                return [{"name": e.get("name", e.get("device", "")),
                         "type": e.get("type", ""),
                         "soft": bool(e.get("soft", False)),
                         "hard": bool(e.get("hard", False))} for e in entries]
        except (ValueError, TypeError):
            pass
    code, out, _ = util.run(["rfkill", "list"], timeout=10)
    result = []
    if code == 0:
        for line in out.splitlines():
            if ":" in line:
                number, rest = line.split(":", 1)
                result.append({"name": rest.strip(), "type": "", "soft": "soft blocked" in line,
                               "hard": "hard blocked" in line})
    return result


def iw_devices() -> str:
    tool = util.which("iw") or "iw"
    code, out, err = util.run([tool, "dev"], timeout=10)
    return (out + err).strip() if code == 0 else ""


def firmware_errors() -> list[str]:
    code, out, _ = util.run(["dmesg", "--ctime"], timeout=10)
    if code != 0:
        return []
    result = []
    for line in out.splitlines():
        low = line.lower()
        if any(word in low for word in ("firmware", "iwlwifi", "brcmfmac", "ath10k", "rtw88", "mt76")):
            if any(word in low for word in ("error", "failed", "missing", "-2", "timeout")):
                result.append(line.strip())
    return result[-20:]


def diagnose() -> dict:
    status_data = status()
    devices = device_states()
    services_data = service_state()
    rfkill = rfkill_state()
    iw = iw_devices()
    firmware = firmware_errors()
    checks = []
    wifi_devices = [d for d in devices if d["type"] == "wifi"]
    eth_devices = [d for d in devices if d["type"] == "ethernet"]

    if status_data["state"] in ("connected", "connected (local only)"):
        checks.append({"name": "NetworkManager", "state": "ok", "detail": status_data["state"]})
    elif status_data["state"] == "unknown":
        checks.append({"name": "NetworkManager", "state": "error", "detail": "nmcli did not report a state"})
    else:
        checks.append({"name": "NetworkManager", "state": "warning", "detail": status_data["state"]})

    if services_data.get("NetworkManager") != "active":
        checks.append({"name": "NetworkManager service", "state": "error",
                       "detail": services_data.get("NetworkManager", "inactive")})
    if not util.which("wpa_supplicant"):
        checks.append({"name": "wpa_supplicant", "state": "error",
                       "detail": "wpasupplicant is not installed"})
    elif services_data.get("wpa_supplicant") == "active":
        checks.append({"name": "wpa_supplicant", "state": "ok", "detail": "active"})
    else:
        checks.append({"name": "wpa_supplicant", "state": "ok",
                       "detail": "installed; NetworkManager owns it over D-Bus (service inactive is normal)"})

    if wifi_devices:
        for d in wifi_devices:
            if d["state"] == "unavailable":
                reasons = []
                if any(x.get("soft") or x.get("hard") for x in rfkill):
                    reasons.append("rfkill is blocking a radio")
                if not util.which("wpa_supplicant"):
                    reasons.append("wpasupplicant is missing")
                if firmware:
                    reasons.append("kernel firmware errors are present")
                detail = "; ".join(reasons) or "no rfkill/firmware error was detected; inspect iwlwifi/NetworkManager logs"
                checks.append({"name": f"Wi-Fi {d['device']}", "state": "error", "detail": detail})
            elif d["state"] != "connected":
                checks.append({"name": f"Wi-Fi {d['device']}", "state": "warning",
                               "detail": d["state"]})
            else:
                checks.append({"name": f"Wi-Fi {d['device']}", "state": "ok",
                               "detail": d["connection"] or "connected"})
    else:
        checks.append({"name": "Wi-Fi hardware", "state": "unavailable",
                       "detail": "No Wi-Fi interface was enumerated"})

    if not wifi_devices and not eth_devices:
        checks.append({"name": "Ethernet hardware", "state": "unavailable",
                       "detail": "No Ethernet interface was enumerated"})

    for r in rfkill:
        if r.get("soft") or r.get("hard"):
            checks.append({"name": "rfkill", "state": "error",
                           "detail": f"{r.get('name', 'radio')} is blocked"})

    if firmware:
        checks.append({"name": "Wireless firmware", "state": "warning",
                       "detail": " | ".join(firmware[-2:])})
    if not iw:
        checks.append({"name": "iw inventory", "state": "warning",
                       "detail": "`iw dev` returned no interface inventory"})
    if not dns_servers():
        checks.append({"name": "DNS", "state": "warning", "detail": "No nameserver in /etc/resolv.conf"})

    return {"status": status_data, "devices": devices, "services": services_data,
            "rfkill": rfkill, "firmware_errors": firmware, "iw": iw, "checks": checks}
