#!/usr/bin/python3
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Aureon Control Center — one place for the operating system's settings."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, "/usr/lib/python3/dist-packages")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QMainWindow, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from aureonlib import hardware, system, util
from aureonlib import qt

HELPER = "/usr/libexec/aureon-helper"
PROFILE_FILE = Path("/etc/aureon/profile")
PROFILES = {
    "minimal": "Minimal — lean Plasma desktop with essential utilities",
    "standard": "Standard — full Aureon desktop, hardware tools, and software center",
    "gaming": "Gaming — Standard plus MangoHud, GameMode, Lutris, Wine, and OBS",
}


def version() -> tuple[str, str]:
    data = util.parse_os_release()
    return data.get("VERSION", "1.2"), data.get("VERSION_CODENAME", "aurora")


def current_profile() -> str:
    try:
        value = PROFILE_FILE.read_text().strip()
        return value if value in PROFILES else "standard"
    except OSError:
        return "standard"


class Launcher:
    """Small helper for opening the other Aureon applications."""

    @staticmethod
    def open(command: list[str], parent=None):
        try:
            subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            qt.error(parent, "Not installed", f"{command[0]} is not installed on this system.")


class ControlCenter(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Aureon Control Center")
        self.resize(1180, 800)
        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        v, codename = version()
        lay.addWidget(qt.header("Control Center",
                                f"Aureon Linux {v} · {codename.title()} · {system.cpu_info().model}"))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        scroll.setWidget(body)
        lay.addWidget(scroll, 1)
        content = QVBoxLayout(body)
        content.setContentsMargins(24, 20, 24, 24)
        content.setSpacing(18)

        content.addWidget(self.profile_card())
        content.addWidget(self.status_card())
        content.addWidget(qt.label("Applications & settings", "Section"))
        content.addWidget(self.app_grid())
        content.addStretch(1)

    # ---------------------------------------------------------- profile
    def profile_card(self) -> QWidget:
        card = qt.card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(8)
        row = QHBoxLayout()
        row.addWidget(qt.label("Installation profile", "Section"))
        row.addStretch(1)
        self.profile_value = qt.label("", "Accent")
        row.addWidget(self.profile_value)
        lay.addLayout(row)
        note = qt.label("The profile controls which optional software is installed. "
                        "Changing it uses APT and may require network access. "
                        "Nothing is applied at boot.", "Muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        row = QHBoxLayout()
        self.profile_combo = QComboBox()
        for key, text in PROFILES.items():
            self.profile_combo.addItem(text, key)
        idx = self.profile_combo.findData(current_profile())
        self.profile_combo.setCurrentIndex(max(0, idx))
        row.addWidget(self.profile_combo, 1)
        apply = qt.button("Apply profile", primary=True)
        apply.clicked.connect(self.apply_profile)
        row.addWidget(apply)
        lay.addLayout(row)
        self.profile_status = qt.label("", "Muted")
        self.profile_status.setWordWrap(True)
        lay.addWidget(self.profile_status)
        self.profile_value.setText(current_profile().title())
        return card

    def apply_profile(self):
        name = self.profile_combo.currentData()
        if name == current_profile():
            self.profile_status.setText("That profile is already active.")
            return
        if not qt.confirm(self, "Change installation profile",
                          f"Switch to the {name.title()} profile?\n\n"
                          "This will install or remove the optional gaming packages. "
                          "APT may need network access. Core system and security packages "
                          "are never removed."):
            return
        self.profile_status.setText("Applying profile…")
        QApplication.processEvents()

        def work():
            return util.run_privileged([HELPER, "profile-set", name], timeout=1800)

        def done(code, text):
            if code == 0:
                self.profile_value.setText(name.title())
                self.profile_status.setText("Profile applied. A reboot is recommended if drivers changed.")
            else:
                self.profile_status.setText(f"Could not apply profile (exit {code}); see output.")
                qt.error(self, "Profile change failed", text[-3000:] or "No output")

        qt.run_async(work, done)

    # ----------------------------------------------------------- status
    def status_card(self) -> QWidget:
        card = qt.card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.addWidget(qt.label("System status", "Section"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        pw = hardware.current_power_profile() or "not available"
        bat = hardware.batteries()
        battery = f"{bat[0].percentage}% ({bat[0].status})" if bat else "desktop / no battery"
        self.status_labels = {}
        items = [
            ("Power profile", pw),
            ("Battery", battery),
            ("Secure Boot", "enabled" if Path("/sys/firmware/efi/efivars").exists() and self.secure_boot() else "not enabled / BIOS"),
            ("Firewall", self.unit_active("ufw")),
            ("AppArmor", self.unit_active("apparmor")),
            ("Disk encryption", "LUKS detected" if self.luks() else "not detected"),
        ]
        for i, (key, value) in enumerate(items):
            box = QVBoxLayout()
            box.addWidget(qt.label(key, "Muted"))
            lab = qt.label(str(value), "Big")
            lab.setWordWrap(True)
            box.addWidget(lab)
            self.status_labels[key] = lab
            grid.addLayout(box, i // 3, i % 3)
        lay.addLayout(grid)
        return card

    @staticmethod
    def unit_active(unit: str) -> str:
        code, out, _ = util.run(["systemctl", "is-active", unit], timeout=6)
        return "active" if code == 0 and out.strip() == "active" else "inactive"

    @staticmethod
    def secure_boot() -> bool:
        for path in Path("/sys/firmware/efi/efivars").glob("SecureBoot-*"):
            try:
                return bool(path.read_bytes()[4])
            except OSError:
                return False
        return False

    @staticmethod
    def luks() -> bool:
        code, out, _ = util.run(["lsblk", "-o", "TYPE"], timeout=10)
        return "crypt" in out.split()

    # ------------------------------------------------------------- apps
    def app_grid(self) -> QWidget:
        widget = QWidget()
        grid = QGridLayout(widget)
        grid.setSpacing(12)
        cards = [
            ("Hardware Center", "CPU, GPU, storage, memory, sensors",
             ["aureon-hardware-center"]),
            ("Driver Fetcher", "Detect hardware and install the matching firmware",
             ["aureon-driver-fetcher"]),
            ("Theme Manager", "Eight complete Delfino desktop experiences",
             ["aureon-theme-manager"]),
            ("Laptop Manager", "Battery, brightness, power profiles, radios",
             ["aureon-laptop-manager"]),
            ("Performance Tuner", "Capability-gated CPU and power tuning",
             ["aureon-performance-tuner"]),
            ("Network Manager", "Wi-Fi, DNS, interfaces, connectivity tests",
             ["aureon-network-manager"]),
            ("Software Center", "APT and Flatpak applications",
             ["aureon-software"]),
            ("Update Center", "Signed system and security updates",
             ["aureon-updates"]),
            ("Gaming Center", "Steam, Proton, MangoHud, GameMode",
             ["aureon-gaming"]),
            ("Backup", "Create and restore .tar.zst archives",
             ["aureon-backup"]),
            ("System Cleaner", "Safe cache and temporary-file cleanup",
             ["aureon-system-cleaner"]),
            ("Recovery", "Diagnostics, GRUB, initramfs, snapshots",
             ["aureon-recovery"]),
            ("Accounts", "Users, display names, passwords, and privileges",
             ["aureon-accounts"]),
            ("Audio", "Outputs, inputs, per-application volume, and profiles",
             ["pavucontrol"]),
            ("System Settings", "KDE Plasma settings",
             ["systemsettings"]),
            ("Terminal", "Aureon Konsole profile and shortcuts",
             ["aureon-terminal"]),
        ]
        for i, (title, subtitle, command) in enumerate(cards):
            card = self.app_card(title, subtitle, command)
            grid.addWidget(card, i // 3, i % 3)
        return widget

    def app_card(self, title: str, subtitle: str, command: list[str]) -> QFrame:
        card = qt.card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(4)
        t = qt.label(title, "Section")
        lay.addWidget(t)
        s = qt.label(subtitle, "Muted")
        s.setWordWrap(True)
        lay.addWidget(s)
        lay.addStretch(1)
        b = qt.button("Open")
        b.clicked.connect(lambda: Launcher.open(command, self))
        lay.addWidget(b)
        return card


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Aureon Control Center")
    qt.apply_style(app)
    window = ControlCenter()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
