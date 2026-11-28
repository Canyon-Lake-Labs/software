"""Regression tests for the Claude v1.2 review fixes."""
import tarfile

from aureonlib import backup, hardware, network, tuning, util


def test_split_terse_handles_escaped_colons():
    assert network.split_terse(r"Home\:Net:WPA2:80") == ["Home:Net", "WPA2", "80"]
    assert network.split_terse(r"a\\b:c") == ["a\\b", "c"]
    assert network.split_terse("") == [""] or network.split_terse("") == []


def _supply(root, name, **files):
    d = root / "class/power_supply" / name
    d.mkdir(parents=True)
    (d / "type").write_text("Battery\n")
    for k, v in files.items():
        (d / k).write_text(f"{v}\n")


def test_battery_energy_based(tmp_path, monkeypatch):
    monkeypatch.setattr(hardware, "SYS", tmp_path)
    _supply(tmp_path, "BAT0", status="Discharging", capacity=50,
            energy_now=25_000_000, energy_full=50_000_000,
            energy_full_design=60_000_000, power_now=10_000_000)
    b = hardware.batteries()[0]
    assert not b.charge_based
    assert round(b.wh_now) == 25 and round(b.wh_full) == 50
    assert round(b.watts) == 10
    assert b.health == 83.3


def test_battery_charge_based_negative_current(tmp_path, monkeypatch):
    monkeypatch.setattr(hardware, "SYS", tmp_path)
    _supply(tmp_path, "BAT1", status="Discharging", capacity=40,
            charge_now=2_000_000, charge_full=5_000_000,
            charge_full_design=5_000_000, current_now=-1_000_000,
            voltage_now=12_000_000)
    b = hardware.batteries()[0]
    assert b.charge_based
    assert b.watts is not None and round(b.watts) == 12
    assert b.health == 100.0


def test_tuning_apply_skips_unsupported(monkeypatch):
    calls = []
    caps = {"cpu_governor": True, "cpu_epp": False, "power_profiles": True,
            "governors": ["powersave"], "epp_options": [],
            "power_profile_names": ["balanced"], "daemons": {}}
    monkeypatch.setattr(tuning, "capabilities", lambda: caps)
    monkeypatch.setattr(tuning, "validate", lambda p: (True, []))
    monkeypatch.setattr(tuning, "capture_defaults", lambda: {})
    monkeypatch.setattr(hardware, "set_power_profile", lambda v: calls.append(("pp", v)) or (0, ""))
    monkeypatch.setattr(hardware, "set_cpu_governor", lambda v: calls.append(("gov", v)) or (0, ""))
    monkeypatch.setattr(hardware, "set_cpu_epp", lambda v: calls.append(("epp", v)) or (0, ""))
    code, log = tuning.apply(tuning.TuningProfile("T", "", "balanced", "performance", "power"))
    assert code == 0
    assert calls == [("pp", "balanced")]
    assert "Skipped CPU governor performance" in log and "Skipped EPP" in log


def test_backup_excludes_itself(tmp_path):
    src = tmp_path / "data"
    src.mkdir()
    (src / "a.txt").write_text("hello")
    dest = src / "backups"          # destination inside the source tree
    code, msg = backup.create([str(src)], str(dest))
    assert code == 0, msg
    archive = next(dest.glob("aureon-backup-*.tar.zst"))
    code, _ = backup.verify(str(archive))
    assert code == 0
    assert not list(dest.glob(".aureon-backup-*.list"))
