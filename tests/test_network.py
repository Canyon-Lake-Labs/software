"""NetworkManager terse-output parsing tests."""
from aureonlib import network


def test_single_field_general_output_has_no_colon(monkeypatch):
    def fake(cmd, timeout=10):
        if "STATE" in cmd:
            return 0, "connected\n", ""
        if "CONNECTIVITY" in cmd:
            return 0, "full\n", ""
        if cmd[-1:] == ["wifi"] or "wifi" in cmd:
            return 0, "enabled\n", ""
        return 0, "", ""

    monkeypatch.setattr(network.util, "run", fake)
    monkeypatch.setattr(network, "interfaces", lambda: [])
    state = network.status()
    assert state["state"] == "connected"
    assert state["connectivity"] == "full"
    assert state["wifi"] is True


def test_wifi_scan_falls_back_when_rescan_is_throttled(monkeypatch):
    calls = []

    def fake(cmd, timeout=10):
        calls.append(cmd)
        if "--rescan" in cmd:
            return 1, "", "Scanning not allowed immediately after a previous scan"
        return 0, "*:LabNet:88:WPA2:130 Mbit/s\n:Guest:40::54 Mbit/s\n", ""

    monkeypatch.setattr(network.util, "run", fake)
    nets = network.wifi_scan(True)
    assert [n.ssid for n in nets] == ["LabNet", "Guest"]
    assert nets[0].in_use is True
    assert nets[0].signal == 88
    assert len(calls) == 2
