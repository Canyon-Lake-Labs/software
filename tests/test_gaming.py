from aureonlib import gaming


def component(key, label, identifier, kind="apt"):
    return gaming.Component(key, label, kind, identifier, "test component",
                            installed=False, available=True)


def test_steam_uses_dedicated_helper_action(monkeypatch):
    seen = []
    monkeypatch.setattr(gaming, "components",
                        lambda force=False: [component("steam", "Steam", "steam-installer")])
    monkeypatch.setattr(gaming.util, "privileged_command", lambda argv: argv)
    monkeypatch.setattr(gaming.util, "run",
                        lambda argv, timeout=0: seen.append((argv, timeout)) or (0, "ok", ""))

    code, message = gaming.install_component("steam")

    assert code == 0
    assert seen
    assert seen[0][0] == [gaming.HELPER, "steam-install"]
    assert "ok" in message


def test_other_apt_components_use_apt_install(monkeypatch):
    seen = []
    monkeypatch.setattr(gaming, "components",
                        lambda force=False: [component("lutris", "Lutris", "lutris")])
    monkeypatch.setattr(gaming.util, "privileged_command", lambda argv: argv)
    monkeypatch.setattr(gaming.util, "run",
                        lambda argv, timeout=0: seen.append((argv, timeout)) or (0, "ok", ""))

    code, _ = gaming.install_component("lutris")

    assert code == 0
    assert seen[0][0] == [gaming.HELPER, "apt-install", "lutris"]
