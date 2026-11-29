import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from aureonlib import apt as aptmod
from aureonlib import drivers, gaming, system, theme, util


def test_human_bytes():
    assert util.human_bytes(0) == "0 B"
    assert util.human_bytes(1024) == "1.0 KiB"
    assert util.human_bytes(1536) == "1.5 KiB"
    assert "GiB" in util.human_bytes(3 * 1024**3)


def test_os_release_parser():
    data = util.parse_os_release()
    assert "NAME" in data


def test_package_dataclass():
    p = aptmod.Package(name="bash", version="5.2", installed_version="5.1")
    assert p.upgradable
    assert p.installed
    p2 = aptmod.Package(name="bash", version="5.2")
    assert not p2.upgradable and not p2.installed


def test_cpu_and_memory_reported():
    cpu = system.cpu_info()
    mem = system.memory_info()
    assert cpu.cores >= 1
    assert cpu.threads >= 1
    assert mem.total > 0


def test_kernel_and_os():
    k = system.kernel()
    assert k["release"]
    assert system.os_info()["name"]


def test_gpu_list_shape():
    for gpu in system.gpus():
        assert gpu.vendor in ("NVIDIA", "AMD", "Intel", "Unknown")
        assert gpu.model


def test_profiles_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(gaming, "PROFILE_FILE", tmp_path / "gaming.json")
    profs = gaming.profiles()
    assert "Balanced" in profs
    gaming.set_active("Performance")
    assert gaming.active_profile() == "Performance"
    gaming.save_profile("Custom", {"description": "test", "env": {"MANGOHUD": "1"},
                                   "prefix": ["gamemoderun"], "gamescope": False})
    assert "Custom" in gaming.profiles()
    env = gaming.env_for("Custom")
    assert env["MANGOHUD"] == "1"


def test_launcher_generation(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(gaming, "PROFILE_FILE", tmp_path / "gaming.json")
    out = gaming.make_launcher("Test Game", "true", "Balanced")
    assert out.exists()
    text = out.read_text()
    assert "Exec=" in text
    assert (tmp_path / ".local/bin").exists()


def test_driver_licenses():
    title, text = drivers.license_text("nvidia")
    assert "NVIDIA" in title
    assert "proprietary" in text.lower() or "license" in text.lower()


def test_theme_accents():
    presets = theme.accent_presets()
    assert presets["Aurora Cyan"] == (56, 225, 255)


def test_cli_version():
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, PYTHONPATH=str(root / "lib"), NO_COLOR="1")
    proc = subprocess.run([sys.executable, str(root / "cli/aureon"), "--version"],
                          capture_output=True, text=True, env=env, timeout=60)
    assert proc.returncode == 0
    assert "Aureon Linux 1.3" in proc.stdout


def test_cli_about_and_system():
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, PYTHONPATH=str(root / "lib"), NO_COLOR="1")
    about = subprocess.run([sys.executable, str(root / "cli/aureon"), "about"],
                           capture_output=True, text=True, env=env, timeout=60)
    assert about.returncode == 0
    assert "AUREON LINUX" in about.stdout
    sysout = subprocess.run([sys.executable, str(root / "cli/aureon"), "system"],
                            capture_output=True, text=True, env=env, timeout=60)
    assert sysout.returncode == 0
    assert "Kernel" in sysout.stdout


def test_helper_rejects_absolute_paths(tmp_path):
    root = Path(__file__).resolve().parents[1]
    proc = subprocess.run([sys.executable, str(root / "cli/aureon-helper"),
                           "apt-install", "; rm -rf /"],
                          capture_output=True, text=True, timeout=30)
    # Must refuse because it is not root, or because the name is invalid.
    assert proc.returncode != 0


def test_hardware_probes_shape():
    from aureonlib import hardware
    assert isinstance(hardware.batteries(), list)
    assert isinstance(hardware.backlights(), list)
    assert isinstance(hardware.cpu_frequency().governors, list)
    assert isinstance(hardware.gpu_metrics(), list)
    assert isinstance(hardware.thermal_throttle(), dict)


def test_tuning_profiles_and_validation():
    from aureonlib import tuning
    profs = tuning.profiles()
    assert set(tuning.PROFILES) <= set(profs)
    ok, notes = tuning.validate(profs["Balanced"])
    assert isinstance(ok, bool)
    assert isinstance(notes, list)


def test_cleaner_targets_are_allowlisted():
    from aureonlib import cleaner
    targets = cleaner.targets()
    assert targets
    assert len({t.key for t in targets}) == len(targets)
    home = str(Path.home())
    for t in targets:
        assert t.path.startswith((home, "/var/cache/apt", "/var/log/journal"))


def test_network_module_has_no_shell():
    from aureonlib import network
    assert network.ping("not a host")[0] != 0


def test_apt_candidate_ignores_installed_none(monkeypatch):
    from aureonlib import util

    monkeypatch.setattr(util, "run", lambda argv, timeout=0: (
        0, "pkg:\n  Installed: (none)\n  Candidate: 1.2.3\n", ""))
    assert util.apt_candidate("pkg") == "1.2.3"

    monkeypatch.setattr(util, "run", lambda argv, timeout=0: (
        0, "pkg:\n  Installed: (none)\n  Candidate: (none)\n", ""))
    assert util.apt_candidate("pkg") == ""
