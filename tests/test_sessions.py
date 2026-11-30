from aureonlib import sessions


def test_session_catalog_is_fixed_and_plasma_is_not_removed():
    assert {s.key for s in sessions.SESSIONS} == {"xfce", "ubuntu"}
    assert "xfce4-session" in sessions.get("xfce").packages
    assert "gnome-shell" in sessions.get("ubuntu").packages
    assert "gnome-shell-extension-dashtodock" in sessions.get("ubuntu").packages
    assert "ubuntu-wallpapers" not in sessions.get("ubuntu").packages
    assert all("plasma" not in p for s in sessions.SESSIONS for p in s.packages)
    assert all("sddm" not in p for s in sessions.SESSIONS for p in s.packages)


def test_session_install_uses_dedicated_helper(monkeypatch):
    seen = []

    def fake_run(argv, timeout=0):
        seen.append((argv, timeout))
        if argv[:2] == ["dpkg-query", "-W"]:
            return 1, "", "not installed"
        if argv[:2] == ["apt-cache", "policy"]:
            return 0, "Candidate: 1.0\n", ""
        return 0, "installed", ""

    monkeypatch.setattr(sessions.util, "run", fake_run)
    monkeypatch.setattr(sessions.util, "privileged_command", lambda argv: argv)

    code, message = sessions.install("xfce")

    assert code == 0
    assert seen[-1][0] == [sessions.HELPER, "desktop-session-install", "xfce"]
    assert "installed" in message


def test_unknown_session_rejected(monkeypatch):
    code, message = sessions.install("cinnamon")
    assert code == 2 and "Unknown" in message
