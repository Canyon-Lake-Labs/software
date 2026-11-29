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
