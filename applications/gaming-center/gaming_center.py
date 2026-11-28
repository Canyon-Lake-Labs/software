#!/usr/bin/python3
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Aureon Gaming Center — components, profiles, GPU, Vulkan, Gaming Mode."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, "/usr/lib/python3/dist-packages")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox,
                               QFormLayout, QFrame, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QMainWindow, QPushButton,
                               QTabWidget, QTableWidget, QTableWidgetItem,
                               QTextBrowser, QVBoxLayout, QWidget)

from aureonlib import util
from aureonlib import drivers, gaming
from aureonlib import qt


class LauncherDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Create game launcher")
        self.resize(560, 260)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("My Game")
        self.command = QLineEdit()
        self.command.setPlaceholderText("steam -applaunch 730   or   /path/to/game")
        self.profile = QComboBox()
        for name in gaming.profiles():
            self.profile.addItem(name)
        self.profile.setCurrentText(gaming.active_profile())
        form.addRow("Launcher name", self.name)
        form.addRow("Command", self.command)
        form.addRow("Gaming profile", self.profile)
        lay.addLayout(form)
        note = qt.label("A wrapper script is written to ~/.local/bin and a .desktop entry "
                        "to ~/.local/share/applications. Nothing is installed system-wide.", "Muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                               QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)

    def accept(self):
        if not self.name.text().strip() or not self.command.text().strip():
            qt.error(self, "Missing details", "A name and a command are required.")
            return
        path = gaming.make_launcher(self.name.text().strip(), self.command.text().strip(),
                                    self.profile.currentText())
        qt.info(self, "Launcher created",
                f"Created:\n{path}\n\nIt is available in the application launcher now.")
        super().accept()


class GamingCenter(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Aureon Gaming Center")
        self.resize(1100, 730)
        self.components = []

        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(qt.header("Gaming Center",
                                "Steam, Proton, MangoHud, GameMode, drivers, and performance profiles"))

        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)
        self.tabs.addTab(self.page_components(), "Components")
        self.tabs.addTab(self.page_profiles(), "Profiles")
        self.tabs.addTab(self.page_gpu(), "GPU & drivers")
        self.tabs.addTab(self.page_vulkan(), "Vulkan")
        self.tabs.addTab(self.page_mode(), "Gaming Mode & Proton")

        self.load_components()

    # ---------------------------------------------------------- components
    def page_components(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 16, 18, 16)
        note = qt.label("Install only what you need. Steam and Discord are proprietary; "
                        "Flatpak applications come from Flathub.", "Muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.comp_table = QTableWidget(0, 5)
        self.comp_table.setHorizontalHeaderLabels(
            ["Component", "Description", "Backend", "Status", "Action"])
        self.comp_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.comp_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.comp_table.verticalHeader().setDefaultSectionSize(42)
        lay.addWidget(self.comp_table, 1)
        row = QHBoxLayout()
        b = qt.button("Refresh")
        b.clicked.connect(self.load_components)
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        return page

    def load_components(self):
        self.comp_table.setRowCount(0)
        self.components = gaming.components()
        self.comp_table.setRowCount(len(self.components))
        for i, comp in enumerate(self.components):
            self.comp_table.setItem(i, 0, QTableWidgetItem(comp.label))
            self.comp_table.setItem(i, 1, QTableWidgetItem(comp.description))
            self.comp_table.setItem(i, 2, QTableWidgetItem("Flatpak" if comp.kind == "flatpak" else "APT"))
            status = "Installed" if comp.installed else ("Available" if comp.available else "Unavailable")
            self.comp_table.setItem(i, 3, QTableWidgetItem(status))
            if comp.installed:
                self.comp_table.setCellWidget(i, 4, qt.label("✓", "Accent"))
            elif comp.available:
                btn = qt.button("Install")
                btn.clicked.connect(lambda _=False, key=comp.key, label=comp.label:
                                    self.install(key, label))
                self.comp_table.setCellWidget(i, 4, btn)
            else:
                self.comp_table.setCellWidget(i, 4, qt.label(comp.note or "—", "Muted"))

    def install(self, key: str, label: str):
        def action():
            return gaming.install_component(key)
        qt.show_output(self, f"Installing {label}", action, lambda c, m: self.load_components())

    # ------------------------------------------------------------ profiles
    def page_profiles(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 16, 18, 16)
        note = qt.label("Profiles set environment variables and prefixes for games launched "
                        "through Aureon launchers. They never change the KDE desktop.", "Muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.profile_table = QTableWidget(0, 3)
        self.profile_table.setHorizontalHeaderLabels(["Profile", "Description", "Environment"])
        self.profile_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.profile_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        lay.addWidget(self.profile_table, 1)
        row = QHBoxLayout()
        self.profile_combo = QComboBox()
        for p in gaming.profiles():
            self.profile_combo.addItem(p)
        row.addWidget(self.profile_combo)
        act = qt.button("Activate profile", primary=True)
        act.clicked.connect(self.activate_profile)
        row.addWidget(act)
        create = qt.button("Create game launcher")
        create.clicked.connect(self.create_launcher)
        row.addWidget(create)
        row.addStretch(1)
        lay.addLayout(row)
        self.load_profiles()
        return page

    def load_profiles(self):
        profs = gaming.profiles()
        self.profile_table.setRowCount(len(profs))
        for i, (name, prof) in enumerate(profs.items()):
            self.profile_table.setItem(i, 0, QTableWidgetItem(name))
            self.profile_table.setItem(i, 1, QTableWidgetItem(prof.get("description", "")))
            env = ", ".join(f"{k}={v}" for k, v in prof.get("env", {}).items())
            self.profile_table.setItem(i, 2, QTableWidgetItem(env[:300]))
        self.profile_combo.clear()
        for name in profs:
            self.profile_combo.addItem(name)
        self.profile_combo.setCurrentText(gaming.active_profile())

    def activate_profile(self):
        name = self.profile_combo.currentText()
        gaming.set_active(name)
        qt.info(self, "Gaming profile", f"'{name}' is now active for new Aureon game launchers.")

    def create_launcher(self):
        LauncherDialog(self).exec()

    # ----------------------------------------------------------------- GPU
    def page_gpu(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 16, 18, 16)
        self.gpu_box = QVBoxLayout()
        lay.addLayout(self.gpu_box)
        row = QHBoxLayout()
        b = qt.button("Re-detect", primary=True)
        b.clicked.connect(self.load_gpu)
        row.addWidget(b)
        beta = qt.button("Check PRIME status")
        beta.clicked.connect(self.prime)
        row.addWidget(beta)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        self.load_gpu()
        return page

    def load_gpu(self):
        while self.gpu_box.count():
            item = self.gpu_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for state in drivers.detect():
            frame = qt.card()
            row = QHBoxLayout(frame)
            row.setContentsMargins(16, 12, 16, 12)
            col = QVBoxLayout()
            col.addWidget(qt.label(f"{state.vendor} · {state.model}", "Section"))
            col.addWidget(qt.label(state.status, "Accent"))
            adv = qt.label(state.recommendation, "Muted")
            adv.setWordWrap(True)
            col.addWidget(adv)
            row.addLayout(col, 1)
            if state.component == "nvidia":
                btn = qt.button("Install NVIDIA driver", primary=True)
                btn.clicked.connect(self.install_nvidia)
                row.addWidget(btn)
            self.gpu_box.addWidget(frame)

    def install_nvidia(self):
        title, text = drivers.license_text("nvidia")
        if not qt.confirm(self, title, text + "\n\nInstall now?"):
            return
        qt.show_output(self, "Installing NVIDIA driver", lambda: drivers.install("nvidia"),
                       lambda c, m: self.load_gpu())

    def prime(self):
        text = drivers.prime_status()
        qt.info(self, "PRIME / GPU providers", text or "No NVIDIA PRIME information available.")

    # -------------------------------------------------------------- Vulkan
    def page_vulkan(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 16, 18, 16)
        row = QHBoxLayout()
        b = qt.button("Run vulkaninfo summary", primary=True)
        b.clicked.connect(self.run_vulkan)
        row.addWidget(b)
        inst = qt.button("Install Vulkan tools")
        inst.clicked.connect(lambda: self.install("vulkan", "Vulkan tools"))
        row.addWidget(inst)
        row.addStretch(1)
        lay.addLayout(row)
        self.vulkan_view = QTextBrowser()
        self.vulkan_view.setFontFamily("Noto Sans Mono")
        lay.addWidget(self.vulkan_view, 1)
        self.vulkan_view.setPlainText(
            "Vulkan diagnostics show the ICDs, devices, and driver versions visible to "
            "applications. Run the summary above; a working setup lists your GPU and a "
            "Mesa, RADV, ANV, or NVIDIA driver.")
        return page

    def run_vulkan(self):
        self.vulkan_view.setPlainText("Running vulkaninfo…")

        def probe():
            return 0, gaming.vulkan_summary()

        qt.run_async(probe, lambda c, m: self.vulkan_view.setPlainText(m))

    # ------------------------------------------------------------- mode
    def page_mode(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 16, 18, 16)
        row = QHBoxLayout()
        launch = qt.button("Launch Gaming Mode", primary=True)
        launch.clicked.connect(self.launch_mode)
        row.addWidget(launch)
        steam = qt.button("Install Steam")
        steam.clicked.connect(lambda: self.install("steam", "Steam"))
        row.addWidget(steam)
        row.addStretch(1)
        lay.addLayout(row)

        proton = qt.card()
        pl = QVBoxLayout(proton)
        pl.setContentsMargins(16, 12, 16, 12)
        pl.addWidget(qt.label("Proton", "Section"))
        versions = gaming.proton_versions()
        pl.addWidget(qt.label("Installed runtimes: " + (", ".join(versions) if versions else "none yet"),
                              "Muted"))
        guide = qt.label(
            "Enable Steam Play for all titles in Steam → Settings → Compatibility. "
            "Proton Experimental is the recommended default. Per-game overrides are available "
            "in each game's Properties → Compatibility tab. Proton logs live in the game's "
            "compatdata prefix; use 'PROTON_LOG=1 %command%' in launch options to capture them.",
            "Muted")
        guide.setWordWrap(True)
        pl.addWidget(guide)
        lay.addWidget(proton)

        mode = qt.card()
        ml = QVBoxLayout(mode)
        ml.setContentsMargins(16, 12, 16, 12)
        ml.addWidget(qt.label("Gaming Mode", "Section"))
        text = qt.label(
            "Gaming Mode launches Steam Big Picture full-screen with your active Aureon gaming "
            "profile. It is an ordinary application: closing it returns you to Plasma. "
            "Gamescope is not packaged in Debian 13; when available it is used automatically. "
            "The standard KDE desktop is never replaced or modified.",
            "Muted")
        text.setWordWrap(True)
        ml.addWidget(text)
        lay.addWidget(mode)

        self.mode_status = qt.label("", "Muted")
        lay.addWidget(self.mode_status)
        lay.addStretch(1)
        return page

    def launch_mode(self):
        code, msg = gaming.launch_gaming_mode()
        if code == 0:
            self.mode_status.setText(f"Started: {msg}")
        else:
            qt.info(self, "Gaming Mode", msg)


def main() -> int:
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Aureon Gaming Center")
    app.setDesktopFileName("com.canyonlakelabs.aureon.gaming")
    qt.apply_style(app)
    win = GamingCenter()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
