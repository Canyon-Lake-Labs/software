"""Delfino theme catalog, backend and Theme Manager tests."""
import io
import json
import os
import shutil
import zipfile
from pathlib import Path

import pytest

from aureonlib import themes

CATALOG = Path(__file__).resolve().parents[2] / "Aureon-Linux/config/aureon/themes"
IDS = ["xp", "7", "10", "11", "ubuntu", "ubuntu-unity", "ubuntu-classic", "kde"]

pytestmark = pytest.mark.skipif(not CATALOG.is_dir(), reason="Aureon-Linux catalog not checked out")


@pytest.fixture
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local/share"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv(themes.THEME_SOURCE_ENV, str(CATALOG))
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    return home


class FakeKde:
    """Stands in for the KDE tools: records commands and keeps a config store."""

    def __init__(self, fail=None, present=None):
        self.calls, self.store, self.fail = [], {}, fail
        self.present = present

    def which(self, name):
        if self.present is not None and name not in self.present:
            return None
        return "/usr/bin/" + name

    def run(self, cmd, timeout=60):
        self.calls.append(cmd)
        name = Path(cmd[0]).name
        if self.fail and self.fail in cmd[0:1] + [name]:
            return 1, "", f"{name} exploded"
        if name == "kreadconfig6":
            k = (cmd[2], cmd[4], cmd[6])
            return 0, self.store.get(k, themes.UNSET) + "\n", ""
        if name == "kwriteconfig6":
            k = (cmd[2], cmd[4], cmd[6])
            if cmd[7] == "--delete":
                self.store.pop(k, None)
            else:
                self.store[k] = cmd[7]
        return 0, "", ""


@pytest.fixture
def kde(monkeypatch, env):
    fake = FakeKde()
    monkeypatch.setattr(themes.util, "which", fake.which)
    monkeypatch.setattr(themes, "_run", fake.run)
    monkeypatch.setattr(themes, "_find_tool", fake.which)
    monkeypatch.setattr(themes, "_plasmoid_present", lambda p: True)
    return fake


def test_catalog_has_all_eight_valid_themes(env):
    found = {t.id: t for t in themes.discover()}
    assert sorted(found) == sorted(IDS)
    assert found["kde"].data["default"] is True
    assert found["7"].data["default"] is False
    groups = themes.grouped()
    assert [t.id for t in groups["native"]] == ["kde"]
    assert {t.id for t in groups["ubuntu"]} == {"ubuntu", "ubuntu-unity", "ubuntu-classic"}
    assert set(found["xp"].variants) == {"blue", "silver", "olive"}
    assert {"center", "left"} <= set(found["11"].variants)


@pytest.mark.parametrize("tid", IDS)
def test_every_theme_validates_and_has_assets(tid):
    assert themes.validate_dir(CATALOG / tid) == []
    data = json.loads((CATALOG / tid / "theme.json").read_text())
    for v in data["variants"].values():
        assert (CATALOG / tid / v["preview"]).stat().st_size > 0
        assert (CATALOG / tid / v["preview_svg"]).read_text().lstrip().startswith("<svg")
    assert "getApiVersion" in (CATALOG / tid / "layout.js").read_text()


def test_validation_rejects_bad_manifests(tmp_path):
    shutil.copytree(CATALOG / "kde", tmp_path / "kde")
    data = json.loads((tmp_path / "kde/theme.json").read_text())
    data["id"] = "Bad Id"
    data["layout"]["script"] = "../../etc/passwd"
    data["behavior"]["config"].append({"file": "/etc/shadow", "group": "a", "key": "b", "value": "c"})
    data["variants"]["dark"]["wallpaper"] = "/abs/path.png"
    errors = themes.validate_manifest(data, tmp_path / "kde")
    text = " ".join(errors)
    assert "id must match" in text and "layout.script" in text
    assert "behavior.config" in text and "wallpaper" in text


def test_dependency_report_missing_tools(env, monkeypatch):
    monkeypatch.setattr(themes, "_find_tool", lambda n: None)
    monkeypatch.setattr(themes, "_plasmoid_present", lambda p: False)
    dep = themes.dependencies(themes.get("11"))
    assert not dep["ok"] and dep["state"] == "missing"
    assert "plasma-apply-colorscheme" in dep["missing_tools"]
    assert "qdbus6 | qdbus-qt6 | qdbus" in dep["missing_tools"]
    assert "org.kde.plasma.kickoff" in dep["missing_plasmoids"]


def test_dependency_report_ready_and_degraded(kde, monkeypatch):
    monkeypatch.setattr(themes, "installed_icon_themes", lambda: ["Aureon"])
    monkeypatch.setattr(themes, "installed_cursor_themes", lambda: ["breeze_cursors"])
    assert themes.dependencies(themes.get("kde"))["state"] == "ready"
    monkeypatch.setattr(themes, "installed_icon_themes", lambda: [])
    dep = themes.dependencies(themes.get("kde"))
    assert dep["ok"] and dep["state"] == "degraded" and dep["notes"]


def test_apply_fails_clearly_without_session_or_plasmashell(kde, monkeypatch):
    monkeypatch.delenv("XDG_SESSION_TYPE")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.delenv("DISPLAY", raising=False)
    res = themes.apply("kde")
    assert not res.ok and "No graphical session" in res.text()
    assert not any(Path(c[0]).name == "plasma-apply-colorscheme" for c in kde.calls)
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    monkeypatch.setattr(themes, "plasmashell_running", lambda: False)
    res = themes.apply("kde")
    assert not res.ok and "plasmashell is not running" in res.text()
    assert not themes.list_snapshots()


def test_apply_runs_real_tools_and_saves_selection(kde, monkeypatch, env):
    monkeypatch.setattr(themes, "plasmashell_running", lambda: True)
    monkeypatch.setattr(themes, "installed_icon_themes", lambda: ["Aureon"])
    monkeypatch.setattr(themes, "installed_cursor_themes", lambda: ["breeze_cursors"])
    res = themes.apply("11", "left", {"cursor_size": 32, "cursor": "breeze_cursors"})
    assert res.ok, res.text()
    names = [Path(c[0]).name for c in kde.calls]
    for tool in ("plasma-apply-colorscheme", "plasma-apply-desktoptheme", "plasma-apply-cursortheme",
                 "plasma-apply-wallpaperimage", "qdbus6"):
        assert tool in names
    script = next(c[-1] for c in kde.calls if c[-1].startswith("var AUREON"))
    assert '"alignment": "left"' in script and "getApiVersion" in script and "$HOME" not in script
    assert kde.store[("kcminputrc", "Mouse", "cursorSize")] == "32"
    assert kde.store[("kdeglobals", "Sounds", "Theme")] == "aureon-11"
    sel = json.loads((env / ".config/aureon/theme.json").read_text())
    assert sel["theme"] == "11" and sel["variant"] == "left"
    assert (env / ".local/share/color-schemes/AureonFluentLeft.colors").is_file()
    assert (env / ".local/share/sounds/aureon-11/index.theme").is_file()


def test_failed_step_rolls_back_and_is_not_success(kde, monkeypatch, env):
    monkeypatch.setattr(themes, "plasmashell_running", lambda: True)
    kde.store[("kdeglobals", "General", "ColorScheme")] = "OldScheme"
    kde.fail = "plasma-apply-desktoptheme"
    res = themes.apply("kde")
    assert not res.ok
    assert "exploded" in res.text() and "Rolling back" in res.text()
    assert kde.store[("kdeglobals", "General", "ColorScheme")] == "OldScheme"
    assert not (env / ".config/aureon/theme.json").exists()


def test_state_capture_and_restore_roundtrip(kde, monkeypatch, env):
    monkeypatch.setattr(themes, "plasmashell_running", lambda: True)
    cfg = env / ".config"
    cfg.mkdir(parents=True)
    (cfg / themes.APPLETSRC).write_text("[Containments][1]\noriginal=yes\n")
    kde.store[("kdeglobals", "General", "ColorScheme")] = "BreezeLight"
    kde.store[("plasmarc", "Theme", "name")] = "breeze"
    assert themes.apply("10", "dark").ok
    (cfg / themes.APPLETSRC).write_text("changed=yes\n")
    res = themes.restore_previous()
    assert res.ok, res.text()
    assert kde.store[("kdeglobals", "General", "ColorScheme")] == "BreezeLight"
    assert ("kdeglobals", "Sounds", "Theme") not in kde.store  # absent key was deleted again
    assert "original=yes" in (cfg / themes.APPLETSRC).read_text()
    assert not themes.list_snapshots()
    assert not themes.restore_previous().ok


def test_reset_applies_default_theme(kde, monkeypatch):
    monkeypatch.setattr(themes, "plasmashell_running", lambda: True)
    assert themes.reset_defaults().ok
    assert themes.current_selection()["theme"] == "kde"


def _user_zip(tmp_path, mutate=None, name="mytheme"):
    src = tmp_path / "src" / name
    shutil.copytree(CATALOG / "kde", src)
    data = json.loads((src / "theme.json").read_text())
    data["id"], data["name"], data["default"] = name, "My Theme", False
    (src / "theme.json").write_text(json.dumps(data))
    out = tmp_path / f"{name}.zip"
    with zipfile.ZipFile(out, "w") as zf:
        for f in src.rglob("*"):
            if f.is_file():
                zf.write(f, f"{name}/{f.relative_to(src)}")
        if mutate:
            mutate(zf)
    return out


def test_export_import_roundtrip(env, tmp_path):
    archive = _user_zip(tmp_path)
    t = themes.import_theme(archive)
    assert t.source == "user" and t.path == env / ".local/share/aureon/themes/mytheme"
    out = themes.export_theme("mytheme", tmp_path / "exported")
    assert out.suffix == ".zip" and themes.import_theme(out).id == "mytheme"
    themes.remove_user_theme("mytheme")
    with pytest.raises(themes.ThemeError):
        themes.get("mytheme")
    with pytest.raises(themes.ThemeError, match="Built-in"):
        themes.remove_user_theme("kde")


@pytest.mark.parametrize("evil", ["../escape.json", "/abs/x.json", "mytheme/../../x.json",
                                  "mytheme\\..\\x.json", "mytheme/run.sh"])
def test_import_rejects_unsafe_members(env, tmp_path, evil):
    archive = _user_zip(tmp_path, lambda zf: zf.writestr(evil, "x"))
    with pytest.raises(themes.ThemeError):
        themes.import_theme(archive)
    assert not (tmp_path / "escape.json").exists() and not (env / "escape.json").exists()
    assert not (env / ".local/share/aureon/themes").exists()


def test_import_rejects_symlink_builtin_id_and_garbage(env, tmp_path):
    def link(zf):
        info = zipfile.ZipInfo("mytheme/link.json")
        info.external_attr = (0o120777) << 16
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(themes.ThemeError, match="symbolic"):
        themes.import_theme(_user_zip(tmp_path, link))
    clash = _user_zip(tmp_path / "c", name="kde") if (tmp_path / "c").mkdir() is None else None
    with pytest.raises(themes.ThemeError, match="built-in"):
        themes.import_theme(clash)
    bad = tmp_path / "bad.zip"
    bad.write_text("not a zip")
    with pytest.raises(themes.ThemeError):
        themes.import_theme(bad)


def test_user_theme_cannot_shadow_builtin(env, tmp_path):
    shutil.copytree(CATALOG / "kde", env / ".local/share/aureon/themes/kde")
    assert [t.source for t in themes.discover() if t.id == "kde"] == ["system"]


def test_theme_manager_gui_smoke(qapp, kde, monkeypatch):
    monkeypatch.setattr(themes, "plasmashell_running", lambda: True)
    import theme_manager
    win = theme_manager.ThemeManager()
    ids = [win.list.item(i).data(0x100) for i in range(win.list.count())]
    assert [i for i in ids if i] and set(i for i in ids if i) == set(IDS)
    headings = [win.list.item(i).text() for i in range(win.list.count()) if not win.list.item(i).data(0x100)]
    assert headings == ["WINDOWS-INSPIRED", "UBUNTU-INSPIRED", "NATIVE"]
    assert not win.preview.pixmap().isNull()
    assert win.variant.count() >= 1 and win.desc.text()
    assert "Dependencies" in win.deps.text()
    for b in (win.apply_btn, win.restore_btn, win.reset_btn, win.import_btn, win.export_btn):
        assert b.text()
    assert win.overrides() == {}


# ---- verification status ---------------------------------------------------

LIVE = {"status": "live-tested", "tested_on": "2026-11-01", "environment": "Plasma 6.2 Wayland, VM",
        "notes": "Applied and restored."}


def _manifest(tmp_path, ver="absent"):
    shutil.copytree(CATALOG / "kde", tmp_path / "kde")
    data = json.loads((tmp_path / "kde/theme.json").read_text())
    data.pop("verification", None)
    if ver != "absent":
        data["verification"] = ver
    return data, tmp_path / "kde"


def test_verification_absent_is_untested_not_invalid(tmp_path):
    data, root = _manifest(tmp_path)
    assert themes.validate_manifest(data, root) == []
    v = themes.verification(data)
    assert v["state"] == "untested" and v["label"] == "NOT LIVE-TESTED" and not v["date"]


def test_verification_live_and_partial(tmp_path):
    data, root = _manifest(tmp_path, dict(LIVE, variants=["dark"]))
    assert themes.validate_manifest(data, root) == []
    v = themes.verification(data)
    assert v["state"] == "live-tested" and v["label"] == "LIVE-TESTED"
    assert (v["date"], v["variants"]) == ("2026-11-01", ["dark"]) and "Wayland" in v["environment"]
    data["verification"] = dict(LIVE, status="partial")
    assert themes.validate_manifest(data, root) == []
    assert themes.verification(data)["label"] == "PARTIALLY TESTED"
    data["verification"] = {"status": "untested", "notes": "Not yet."}
    assert themes.validate_manifest(data, root) == []
    assert themes.verification(data)["state"] == "untested"


@pytest.mark.parametrize("bad", [
    "live", [], {}, {"status": "great"},
    {"status": "live-tested"},
    {"status": "live-tested", "tested_on": "2026-11-01"},
    {"status": "partial", "tested_on": "2026-13-45", "environment": "x"},
    {"status": "live-tested", "tested_on": "2999-01-01", "environment": "x"},
    dict(LIVE, extra="nope"),
    dict(LIVE, notes=""),
    dict(LIVE, environment=5),
    dict(LIVE, variants=["nonexistent"]),
    dict(LIVE, variants="dark"),
    {"status": "untested", "tested_on": "2026-11-01"},
])
def test_verification_malformed_rejected(tmp_path, bad):
    data, root = _manifest(tmp_path, bad)
    errors = themes.validate_manifest(data, root)
    assert errors and all("verification" in e for e in errors)
    assert themes.verification(data)["state"] == "untested"


def test_verification_summary_counts(env):
    base = themes.discover()
    summary = themes.verification_summary(base)
    assert summary["partial"] == len(base) == 8
    assert summary["live-tested"] == 0 and summary["untested"] == 0
    a, b, c = base[:3]
    a.data["verification"] = dict(LIVE)
    b.data["verification"] = dict(LIVE, status="partial")
    c.data["verification"] = {"status": "bogus"}
    s = themes.verification_summary(base)
    assert (s["total"], s["live-tested"], s["partial"], s["untested"]) == (8, 1, 6, 1)
    assert a.id in s["ids"]["live-tested"] and len(s["ids"]["live-tested"]) == 1
    assert c.id in s["ids"]["untested"]
    assert a.verification["state"] == "live-tested"


def test_user_import_cannot_self_certify(env, tmp_path):
    t = themes.import_theme(_user_zip(tmp_path))
    data = json.loads((t.path / "theme.json").read_text())
    data["verification"] = dict(LIVE)
    (t.path / "theme.json").write_text(json.dumps(data))
    v = themes.get("mytheme").verification
    assert v["state"] == "untested" and v["claimed"] == "live-tested"


def test_theme_manager_verification_badge(qapp, kde, monkeypatch):
    monkeypatch.setattr(themes, "plasmashell_running", lambda: True)
    import theme_manager
    win = theme_manager.ThemeManager()
    assert "PARTIALLY TESTED" in win.badge.text()
    assert "Tested on" in win.badge.text()
    win.current.data["verification"] = dict(LIVE, status="partial", notes="<b>x</b>")
    win._show_verification()
    text = win.badge.text()
    assert "PARTIALLY TESTED" in text and "2026-11-01" in text and "Plasma 6.2" in text
    assert "&lt;b&gt;x" in text
    win.current.data["verification"] = dict(LIVE)
    win._show_verification()
    assert "LIVE-TESTED" in win.badge.text() and "NOT" not in win.badge.text()
