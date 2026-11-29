import os
import sys
import tempfile
from pathlib import Path

# Keep tests away from the developer's real configuration.
os.environ.setdefault("HOME", tempfile.mkdtemp(prefix="aureon-test-home-"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("NO_COLOR", "1")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
for app in ("welcome-center", "software-center", "system-manager",
            "update-manager", "gaming-center", "control-center",
            "laptop-manager", "hardware-center", "driver-fetcher", "performance-tuner",
            "network-manager", "backup", "recovery", "system-cleaner", "theme-manager", "accounts"):
    sys.path.insert(0, str(ROOT / "applications" / app))

import pytest


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app
