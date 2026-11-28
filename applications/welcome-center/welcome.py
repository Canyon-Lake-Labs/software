#!/usr/bin/python3
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Aureon Welcome Center — first-boot orientation, drivers, and setup."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, "/usr/lib/python3/dist-packages")

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QMainWindow, QPushButton, QScrollArea, QStackedWidget,
                               QTextBrowser, QVBoxLayout, QWidget)

from aureonlib import (ACCENT, DISTRO_CODENAME, DISTRO_DISPLAY, DISTRO_NAME,
                       DOCS_URL, GOLD, PUBLISHER, SUPPORT_URL, __version__)
from aureonlib import apt as aptmod
from aureonlib import drivers, flatpak, gaming, system, theme, util
from aureonlib import qt

MARKER = util.config_path("welcome-seen")
RECOMMENDED = [
    ("steam", "Steam", "Valve's store, Proton, and library", "apt"),
    ("lutris", "Lutris", "Wine, emulator, and native game manager", "apt"),
    ("heroic", "Heroic", "Epic, GOG, and Amazon Games", "flatpak"),
    ("bottles", "Bottles", "Managed Wine prefixes", "flatpak"),
    ("discord", "Discord", "Voice chat for game nights", "flatpak"),
    ("obs", "OBS Studio", "Recording and streaming", "apt"),
]


def cli_result(args, timeout=300):
    code, out, err = util.run(args, timeout=timeout)
    return code, (out + err).strip()


class WelcomeWindow(QMainWindow):
    def __init__(self, force: bool = False):
        super().__init__()
        self.force = force
        self.setWindowTitle("Aureon Welcome Center")
        self.resize(1180, 760)
        self.setMinimumSize(1080, 680)
        self.summary = system.summary()

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(qt.header("Welcome to Aureon Linux",
                                 f'{DISTRO_NAME} {DISTRO_DISPLAY} "{DISTRO_CODENAME}" · {PUBLISHER}'))

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        root.addLayout(body, 1)

        self.nav = QListWidget()
        self.nav.setFixedWidth(224)
        self.nav.setStyleSheet("""
            QListWidget { background: #0C1420; border: none; border-right: 1px solid #1E2C3D; padding: 12px; }
            QListWidget::item { padding: 11px 12px; margin: 2px 0; border-radius: 7px; }
            QListWidget::item:selected { background: #17424A; }
        """)
        for text, icon in [
            ("Welcome", "aureon-welcome"), ("Drivers", "aureon-system"),
            ("Software", "aureon-software"), ("Gaming", "aureon-gaming"),
            ("Appearance", "preferences-desktop-theme"),
            ("Updates", "aureon-updates"), ("Documentation", "help-contents"),
            ("About", "help-about"),
        ]:
            item = QListWidgetItem(QIcon.fromTheme(icon), text)
            item.setSizeHint(item.sizeHint().expandedTo(item.sizeHint()))
            self.nav.addItem(item)
        body.addWidget(self.nav)

        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)
        self.pages = [
            self.page_welcome(), self.page_drivers(), self.page_software(),
            self.page_gaming(), self.page_appearance(), self.page_updates(),
            self.page_docs(), self.page_about(),
        ]
        for page in self.pages:
            self.stack.addWidget(page)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)

    # ------------------------------------------------------------- helpers
    def page(self, title: str, subtitle: str = "") -> tuple[QWidget, QVBoxLayout]:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        scroll.setWidget(inner)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(28, 24, 28, 28)
        lay.setSpacing(14)
        lay.addWidget(qt.label(title, "Section"))
        if subtitle:
            sub = qt.label(subtitle, "Muted")
            sub.setWordWrap(True)
            lay.addWidget(sub)
        return scroll, lay

    def tile(self, title: str, value: str, note: str = "") -> QFrame:
        frame = qt.card()
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(2)
        lay.addWidget(qt.label(title, "Muted"))
        value_label = qt.label(value, "Big")
        value_label.setWordWrap(True)
        lay.addWidget(value_label)
        if note:
            n = qt.label(note, "Muted")
            n.setWordWrap(True)
            lay.addWidget(n)
        return frame

    # ------------------------------------------------------------- pages
    def page_welcome(self):
        page, lay = self.page("Your system is ready",
                              "Aureon pairs Debian's stable base with a considered KDE Plasma desktop. "
                              "Everything here is optional; nothing is installed without your consent.")
        info = system.os_info()
        cpu = self.summary["cpu"]
        mem = self.summary["memory"]
        grid = QGridLayout()
        grid.setSpacing(12)
        grid.addWidget(self.tile("Distribution", f"{DISTRO_NAME} {DISTRO_DISPLAY}",
                                 f'Codename {DISTRO_CODENAME} · aureon {__version__}'), 0, 0)
        grid.addWidget(self.tile("Kernel", self.summary["kernel"]["release"],
                                 "Debian linux-image-amd64"), 0, 1)
        grid.addWidget(self.tile("Processor", f"{cpu.cores} cores / {cpu.threads} threads",
                                 cpu.model), 0, 2)
        grid.addWidget(self.tile("Memory", util.human_bytes(mem.total),
                                 f"{mem.percent:.0f}% currently in use"), 1, 0)
        gpu_text = self.summary["gpus"][0].model if self.summary["gpus"] else "No discrete GPU"
        gpu_note = self.summary["gpus"][0].vendor if self.summary["gpus"] else "Virtual machine or headless"
        grid.addWidget(self.tile("Graphics", gpu_text, gpu_note), 1, 1)
        grid.addWidget(self.tile("Desktop", "KDE Plasma 6",
                                 "Wayland by default · X11 available at login"), 1, 2)
        lay.addLayout(grid)

        box = qt.card()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(18, 16, 18, 16)
        bl.addWidget(qt.label("First things to do", "Section"))
        tips = [
            "Open the Update Manager and install available security updates.",
            "Visit Drivers to check whether your GPU is using the best driver.",
            "Visit Software to install Steam, Lutris, Heroic, or Discord.",
            "Read the Getting Started guide in Documentation.",
        ]
        for tip in tips:
            t = qt.label("•  " + tip, "Muted")
            t.setWordWrap(True)
            bl.addWidget(t)
        lay.addWidget(box)

        row = QHBoxLayout()
        check = qt.button("Run system check", primary=True)
        check.clicked.connect(self.run_doctor)
        row.addWidget(check)
        upd = qt.button("Check for updates")
        upd.clicked.connect(lambda: self.nav.setCurrentRow(5))
        row.addWidget(upd)
        theme_btn = qt.button("Personalize")
        theme_btn.clicked.connect(lambda: self.nav.setCurrentRow(4))
        row.addWidget(theme_btn)
        row.addStretch(1)
        if util.is_live():
            install = qt.button("Install Aureon Linux", primary=True)
            install.clicked.connect(self.launch_installer)
            row.addWidget(install)
        lay.addLayout(row)
        lay.addStretch(1)
        return page

    def page_drivers(self):
        page, lay = self.page("Graphics drivers",
                              "Aureon uses open-source Mesa drivers by default. NVIDIA's proprietary "
                              "driver is available from Debian non-free after you accept its license.")
        self.driver_box = QVBoxLayout()
        lay.addLayout(self.driver_box)
        row = QHBoxLayout()
        refresh = qt.button("Re-detect hardware")
        refresh.clicked.connect(self.refresh_drivers)
        row.addWidget(refresh)
        row.addStretch(1)
        lay.addLayout(row)
        self.driver_note = qt.label("", "Muted")
        self.driver_note.setWordWrap(True)
        lay.addWidget(self.driver_note)
        lay.addStretch(1)
        self.refresh_drivers()
        return page

    def refresh_drivers(self):
        while self.driver_box.count():
            item = self.driver_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        states = drivers.detect()
        for state in states:
            frame = qt.card()
            row = QHBoxLayout(frame)
            row.setContentsMargins(16, 14, 16, 14)
            col = QVBoxLayout()
            col.addWidget(qt.label(f"{state.vendor} · {state.model}", "Section"))
            col.addWidget(qt.label(state.status, "Accent"))
            advice = qt.label(state.recommendation, "Muted")
            advice.setWordWrap(True)
            col.addWidget(advice)
            row.addLayout(col, 1)
            if state.component == "nvidia":
                btn = qt.button("Install NVIDIA driver", primary=True)
                btn.clicked.connect(lambda _=False, comp="nvidia": self.install_driver(comp))
                row.addWidget(btn)
            elif state.component in ("amd", "intel"):
                btn = qt.button("Open driver notes")
                btn.clicked.connect(lambda _=False, comp=state.component: self.driver_info(comp))
                row.addWidget(btn)
            self.driver_box.addWidget(frame)
        if not states:
            self.driver_box.addWidget(qt.label("No PCI display device detected.", "Muted"))
        self.driver_note.setText(
            "NVIDIA open kernel modules are available for Turing (RTX 20 series) and newer. "
            "Secure Boot requires MOK enrollment after driver installation.")

    def install_driver(self, comp: str):
        title, text = drivers.license_text(comp)
        if not qt.confirm(self, title, text + "\n\nInstall the driver now?"):
            return

        def action():
            return drivers.install(comp)

        qt.show_output(self, f"Installing {title}", action, lambda c, m: self.refresh_drivers())

    def driver_info(self, comp: str):
        title, text = drivers.license_text(comp)
        qt.info(self, title, text)

    def page_software(self):
        page, lay = self.page("Recommended software",
                              "Install with one click. APT packages come from Debian; Flatpak apps "
                              "come from Flathub, which Aureon never enables without asking.")
        flat_card = qt.card()
        fl = QHBoxLayout(flat_card)
        fl.setContentsMargins(16, 12, 16, 12)
        fl.addWidget(qt.label("Flathub", "Section"))
        self.flat_status = qt.label("", "Muted")
        fl.addWidget(self.flat_status)
        fl.addStretch(1)
        self.flat_btn = qt.button("Enable Flathub", primary=True)
        self.flat_btn.clicked.connect(self.enable_flathub)
        fl.addWidget(self.flat_btn)
        lay.addWidget(flat_card)
        self.refresh_flat_status()

        self.soft_box = QVBoxLayout()
        lay.addLayout(self.soft_box)
        self.refresh_software()
        lay.addStretch(1)
        return page

    def refresh_flat_status(self):
        if not flatpak.available():
            self.flat_status.setText("Flatpak is not installed.")
            self.flat_btn.setEnabled(False)
        elif flatpak.has_remote():
            self.flat_status.setText("Flathub is enabled.")
            self.flat_btn.setText("Enabled")
            self.flat_btn.setEnabled(False)
        else:
            self.flat_status.setText("Not enabled.")
            self.flat_btn.setEnabled(True)

    def refresh_software(self):
        while self.soft_box.count():
            item = self.soft_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        comps = {c.key: c for c in gaming.components()}
        for key, name, desc, kind in RECOMMENDED:
            comp = comps.get(key)
            installed = comp.installed if comp else False
            frame = qt.card()
            row = QHBoxLayout(frame)
            row.setContentsMargins(16, 12, 16, 12)
            col = QVBoxLayout()
            col.addWidget(qt.label(name, "Section"))
            d = qt.label(desc + ("  ·  Flatpak" if kind == "flatpak" else "  ·  Debian package"), "Muted")
            col.addWidget(d)
            row.addLayout(col, 1)
            if installed:
                row.addWidget(qt.label("Installed", "Accent"))
            else:
                btn = qt.button("Install")
                btn.clicked.connect(lambda _=False, k=key, n=name: self.install_software(k, n))
                row.addWidget(btn)
            self.soft_box.addWidget(frame)

    def install_software(self, key: str, name: str):
        def action():
            return gaming.install_component(key)
        qt.show_output(self, f"Installing {name}", action,
                       lambda c, m: (self.refresh_software(), self.refresh_flat_status()))

    def enable_flathub(self):
        if not qt.confirm(self, "Enable Flathub?",
                          "Flathub is a third-party application repository operated by the "
                          "Flathub community. Packages are sandboxed by Flatpak, but they are "
                          "not reviewed by Canyon Lake Labs or Debian.\n\nEnable it?"):
            return
        qt.show_output(self, "Enabling Flathub", flatpak.add_flathub,
                       lambda c, m: self.refresh_flat_status())

    def page_gaming(self):
        page, lay = self.page("Gaming setup",
                              "Steam, Proton, MangoHud, GameMode, and Vulkan are one install away. "
                              "Aureon never changes your desktop when you launch a game.")
        status = gaming.status()
        box = qt.card()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(18, 16, 18, 16)
        bl.addWidget(qt.label("Current state", "Section"))
        rows = [
            ("Steam", "installed" if status["steam"] else "not installed"),
            ("Proton runtimes", ", ".join(status["proton"]) or "none found"),
            ("MangoHud", "installed" if status["mangohud"] else "not installed"),
            ("GameMode", "installed" if status["gamemode"] else "not installed"),
            ("Gamescope", "installed" if status["gamescope"] else "not available in Debian 13"),
        ]
        for k, v in rows:
            row = QHBoxLayout()
            row.addWidget(qt.label(k, "Muted"))
            row.addStretch(1)
            row.addWidget(qt.label(v))
            bl.addLayout(row)
        lay.addWidget(box)

        prof = qt.card()
        pl = QHBoxLayout(prof)
        pl.setContentsMargins(16, 12, 16, 12)
        pl.addWidget(qt.label("Active profile", "Section"))
        self.profile_combo = QComboBox()
        for name in gaming.profiles():
            self.profile_combo.addItem(name)
        self.profile_combo.setCurrentText(gaming.active_profile())
        pl.addWidget(self.profile_combo)
        apply_btn = qt.button("Apply")
        apply_btn.clicked.connect(self.apply_profile)
        pl.addWidget(apply_btn)
        pl.addStretch(1)
        lay.addWidget(prof)

        row = QHBoxLayout()
        steam = qt.button("Install Steam", primary=True)
        steam.clicked.connect(lambda: self.install_gaming("steam", "Steam"))
        row.addWidget(steam)
        gc = qt.button("Open Gaming Center")
        gc.clicked.connect(lambda: subprocess.Popen(["aureon-gaming"]))
        row.addWidget(gc)
        mode = qt.button("Launch Gaming Mode")
        mode.clicked.connect(self.launch_gaming_mode)
        row.addWidget(mode)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        return page

    def apply_profile(self):
        name = self.profile_combo.currentText()
        gaming.set_active(name)
        qt.info(self, "Gaming profile", f"'{name}' is now the active profile.\n\n"
                 "New launchers created in the Gaming Center will use it, and "
                 "`aureon gaming mode` applies it to Steam Big Picture.")

    def install_gaming(self, key: str, name: str):
        def action():
            return gaming.install_component(key)
        qt.show_output(self, f"Installing {name}", action)

    def launch_gaming_mode(self):
        code, msg = gaming.launch_gaming_mode()
        if code != 0:
            qt.info(self, "Gaming Mode", msg)

    def page_appearance(self):
        page, lay = self.page("Make it yours",
                              "Every option applies immediately. Dark mode is the default; light mode "
                              "uses the same structure with a brighter palette.")
        schemes = theme.schemes()
        sbox = qt.card()
        sl = QHBoxLayout(sbox)
        sl.setContentsMargins(16, 12, 16, 12)
        sl.addWidget(qt.label("Color scheme", "Section"))
        self.scheme_combo = QComboBox()
        for s in schemes:
            self.scheme_combo.addItem(s["name"], s["id"])
        current = theme.current_scheme()
        for i, s in enumerate(schemes):
            if s["id"] == current:
                self.scheme_combo.setCurrentIndex(i)
        sl.addWidget(self.scheme_combo)
        apply = qt.button("Apply")
        apply.clicked.connect(self.apply_scheme)
        sl.addWidget(apply)
        sl.addStretch(1)
        lay.addWidget(sbox)

        wbox = qt.card()
        wl = QHBoxLayout(wbox)
        wl.setContentsMargins(16, 12, 16, 12)
        wl.addWidget(qt.label("Wallpaper", "Section"))
        self.wall_combo = QComboBox()
        for w in theme.wallpapers():
            self.wall_combo.addItem(w["name"], w["path"])
        wl.addWidget(self.wall_combo)
        wbtn = qt.button("Apply")
        wbtn.clicked.connect(self.apply_wallpaper)
        wl.addWidget(wbtn)
        wl.addStretch(1)
        lay.addWidget(wbox)

        abox = qt.card()
        al = QVBoxLayout(abox)
        al.setContentsMargins(16, 12, 16, 12)
        al.addWidget(qt.label("Accent color", "Section"))
        grid = QGridLayout()
        for i, (name, rgb) in enumerate(theme.accent_presets().items()):
            b = qt.button(name)
            b.setStyleSheet(f"background-color: rgb({rgb[0]},{rgb[1]},{rgb[2]});"
                            "color: #061014; font-weight: 600; border: none; padding: 8px 12px;")
            b.clicked.connect(lambda _=False, r=rgb: self.set_accent(r))
            grid.addWidget(b, i // 4, i % 4)
        al.addLayout(grid)
        lay.addWidget(abox)
        lay.addStretch(1)
        return page

    def apply_scheme(self):
        scheme = self.scheme_combo.currentData()
        code, msg = theme.apply_scheme(scheme)
        if code != 0:
            qt.error(self, "Color scheme", msg)

    def apply_wallpaper(self):
        path = self.wall_combo.currentData()
        code, msg = theme.apply_wallpaper(path)
        if code != 0:
            qt.error(self, "Wallpaper", msg)

    def set_accent(self, rgb):
        code, msg = theme.set_accent(rgb)
        if code != 0:
            qt.error(self, "Accent color", msg)

    def page_updates(self):
        page, lay = self.page("Updates",
                              "Security updates are installed automatically in the background. "
                              "Feature updates and driver changes remain your choice.")
        self.update_label = qt.label("Checking…", "Muted")
        lay.addWidget(self.update_label)
        row = QHBoxLayout()
        check = qt.button("Check now")
        check.clicked.connect(self.check_updates)
        row.addWidget(check)
        manage = qt.button("Open Update Manager", primary=True)
        manage.clicked.connect(lambda: subprocess.Popen(["aureon-updates"]))
        row.addWidget(manage)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        QTimerSingleShot(200, self.check_updates)
        return page

    def check_updates(self):
        from PySide6.QtWidgets import QApplication
        self.update_label.setText("Checking for updates…")
        QApplication.processEvents()
        try:
            ups = aptmod.Apt().upgradable()
        except Exception as exc:
            self.update_label.setText(f"Could not check for updates: {exc}")
            return
        total = len(ups)
        security = sum(1 for p in ups if p.is_security)
        self.update_label.setText(
            f"{total} update(s) available, {security} security." if total
            else "System is up to date.")

    def page_docs(self):
        page, lay = self.page("Documentation and support",
                              "Aureon is independently maintained by Canyon Lake Labs. These resources "
                              "are shipped with the distribution and updated on GitHub.")
        links = [
            ("Installation guide", DOCS_URL + "/installation.md"),
            ("Getting started", DOCS_URL + "/getting-started.md"),
            ("Gaming guide", DOCS_URL + "/gaming.md"),
            ("NVIDIA guide", DOCS_URL + "/nvidia.md"),
            ("AMD guide", DOCS_URL + "/amd.md"),
            ("Troubleshooting", DOCS_URL + "/troubleshooting.md"),
            ("Report an issue", SUPPORT_URL),
        ]
        for title, url in links:
            b = qt.button(title)
            b.setStyleSheet("text-align: left; padding: 10px 14px;")
            b.clicked.connect(lambda _=False, u=url: util.open_url(u))
            lay.addWidget(b)
        note = qt.label("Aureon Linux is not an official Debian, KDE, Valve, Bazzite, or Nobara product.",
                        "Muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        return page

    def page_about(self):
        page, lay = self.page("About Aureon Linux",
                              "An independent Debian-based distribution published by Canyon Lake Labs.")
        text = QTextBrowser()
        text.setOpenExternalLinks(True)
        text.setHtml(f"""
        <h2 style="color:#E6EDF3">Aureon Linux {DISTRO_DISPLAY} “{DISTRO_CODENAME}”</h2>
        <p style="color:#8FA3B8">Version {__version__} · amd64 · Debian 13 base</p>
        <p>Aureon is built and maintained by <b>Canyon Lake Labs</b>. It combines Debian's
        stable base and security process with KDE Plasma 6, a curated gaming stack, and the
        Aureon application suite.</p>
        <p><b>Publisher:</b> {PUBLISHER}<br>
        <b>Website:</b> <a href="https://canyonlakelabs.com/aureon">canyonlakelabs.com/aureon</a><br>
        <b>Source:</b> <a href="https://github.com/Canyon-Lake-Labs/Aureon-Linux">github.com/Canyon-Lake-Labs/Aureon-Linux</a><br>
        <b>Support:</b> <a href="{SUPPORT_URL}">{SUPPORT_URL}</a></p>
        <p style="color:#8FA3B8">Aureon Linux is an independent distribution. It is not an
        official Debian, KDE, Valve, Bazzite, or Nobara product, and is not endorsed by those
        projects. Debian packages retain their upstream licenses.</p>
        """)
        lay.addWidget(text, 1)
        return page

    # ------------------------------------------------------------- actions
    def run_doctor(self):
        qt.show_output(self, "Aureon system check",
                       lambda: cli_result(["aureon", "doctor"]))

    def launch_installer(self):
        if qt.confirm(self, "Install Aureon Linux",
                      "The installer will partition a disk. Back up important data first.\n\n"
                      "Start the installer now?"):
            subprocess.Popen(["/usr/bin/aureon-installer"])

    def closeEvent(self, event):
        util.ensure_state_dirs()
        MARKER.write_text("seen\n")
        super().closeEvent(event)


from PySide6.QtCore import QTimer as _QTimer


def QTimerSingleShot(msec, fn):
    _QTimer.singleShot(msec, fn)


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--autostart", action="store_true")
    args = parser.parse_args(argv)
    if args.autostart and MARKER.exists():
        return 0
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Aureon Welcome Center")
    app.setDesktopFileName("com.canyonlakelabs.aureon.welcome")
    qt.apply_style(app)
    win = WelcomeWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
