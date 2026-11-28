#!/usr/bin/python3
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Aureon System Manager — hardware, services, startup, updates, diagnostics."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, "/usr/lib/python3/dist-packages")

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QGridLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMainWindow, QProgressBar, QPushButton, QTabWidget,
                               QTableWidget, QTableWidgetItem, QTextBrowser,
                               QVBoxLayout, QWidget)

from aureonlib import util
from aureonlib import apt as aptmod
from aureonlib import system
from aureonlib import qt

HELPER = "/usr/libexec/aureon-helper"


class SystemManager(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Aureon System Manager")
        self.resize(1140, 760)
        self.apt = aptmod.Apt()
        self.summary = system.summary()
        self._updating = False

        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(qt.header("System Manager",
                                "Hardware, storage, services, startup, and diagnostics"))

        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)
        self.tabs.addTab(self.page_overview(), "Overview")
        self.tabs.addTab(self.page_hardware(), "Hardware")
        self.tabs.addTab(self.page_storage(), "Storage")
        self.tabs.addTab(self.page_services(), "Services")
        self.tabs.addTab(self.page_startup(), "Startup")
        self.tabs.addTab(self.page_diagnostics(), "Diagnostics")

        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.refresh_live)
        self.timer.start()
        self.refresh_live()

    # ------------------------------------------------------------ overview
    def page_overview(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)

        grid = QGridLayout()
        grid.setSpacing(12)
        self.cpu_tile, self.cpu_value, self.cpu_bar = self.live_tile(
            "Processor", self.summary["cpu"].model)
        self.mem_tile, self.mem_value, self.mem_bar = self.live_tile(
            "Memory", util.human_bytes(self.summary["memory"].total))
        grid.addWidget(self.cpu_tile, 0, 0)
        grid.addWidget(self.mem_tile, 0, 1)

        gpu = self.summary["gpus"][0] if self.summary["gpus"] else None
        grid.addWidget(self.tile("Graphics",
                                 f"{gpu.vendor} {gpu.model}" if gpu else "No GPU detected",
                                 f"driver: {gpu.kernel_module or 'built-in'}" if gpu else
                                 "virtual machine"), 0, 2)
        grid.addWidget(self.tile("Kernel", self.summary["kernel"]["release"],
                                 "Debian linux-image-amd64"), 1, 0)
        grid.addWidget(self.tile("Uptime", self._uptime_text(),
                                 "since last boot"), 1, 1)
        grid.addWidget(self.tile("Desktop session", "KDE Plasma 6", "Wayland default"), 1, 2)
        lay.addLayout(grid)

        disk_box = qt.card()
        dl = QVBoxLayout(disk_box)
        dl.setContentsMargins(16, 12, 16, 12)
        dl.addWidget(qt.label("Root filesystem", "Section"))
        try:
            usage = shutil.disk_usage("/")
            bar = QProgressBar()
            bar.setValue(int(100 * usage.used / usage.total))
            bar.setFormat(f"{util.human_bytes(usage.used)} of {util.human_bytes(usage.total)} used")
            dl.addWidget(bar)
        except OSError:
            dl.addWidget(qt.label("Unavailable", "Muted"))
        lay.addWidget(disk_box)

        row = QHBoxLayout()
        upd = qt.button("Check for updates", primary=True)
        upd.clicked.connect(self.check_updates)
        row.addWidget(upd)
        diag = qt.button("Run diagnostics")
        diag.clicked.connect(lambda: self.tabs.setCurrentIndex(5))
        row.addWidget(diag)
        row.addStretch(1)
        lay.addLayout(row)
        self.update_status = qt.label("", "Muted")
        lay.addWidget(self.update_status)
        lay.addStretch(1)
        return page

    def live_tile(self, title: str, subtitle: str):
        frame = qt.card()
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(4)
        lay.addWidget(qt.label(title, "Muted"))
        value = qt.label("…", "Big")
        lay.addWidget(value)
        bar = QProgressBar()
        bar.setRange(0, 100)
        lay.addWidget(bar)
        sub = qt.label(subtitle, "Muted")
        sub.setWordWrap(True)
        lay.addWidget(sub)
        return frame, value, bar

    def tile(self, title: str, value: str, note: str = "") -> QFrame:
        frame = qt.card()
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(2)
        lay.addWidget(qt.label(title, "Muted"))
        v = qt.label(value, "Big")
        v.setWordWrap(True)
        lay.addWidget(v)
        if note:
            n = qt.label(note, "Muted")
            n.setWordWrap(True)
            lay.addWidget(n)
        return frame

    def _uptime_text(self) -> str:
        s = int(system.uptime())
        d, s = divmod(s, 86400)
        h, s = divmod(s, 3600)
        m, _ = divmod(s, 60)
        return f"{d}d {h}h {m}m" if d else f"{h}h {m}m"

    def refresh_live(self):
        if not self.isVisible():
            return
        cpu = system.cpu_info()
        mem = system.memory_info()
        self.cpu_value.setText(f"{cpu.usage_percent:.0f}%")
        self.cpu_bar.setValue(int(cpu.usage_percent))
        self.mem_value.setText(f"{util.human_bytes(mem.used)} / {util.human_bytes(mem.total)}")
        self.mem_bar.setValue(int(mem.percent))

    def check_updates(self):
        from PySide6.QtWidgets import QApplication
        self.update_status.setText("Checking…")
        QApplication.processEvents()
        try:
            ups = self.apt.upgradable()
        except Exception as exc:
            self.update_status.setText(f"Could not check for updates: {exc}")
            return
        total = len(ups)
        sec = sum(1 for p in ups if p.is_security)
        self.update_status.setText(
            f"{total} update(s) available ({sec} security). "
            "Use the Update Manager to install them." if total else "System is up to date.")

    # ------------------------------------------------------------ hardware
    def page_hardware(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 16, 18, 16)
        self.hw_view = QTextBrowser()
        self.hw_view.setOpenExternalLinks(True)
        lay.addWidget(self.hw_view, 1)
        row = QHBoxLayout()
        b = qt.button("Refresh", primary=True)
        b.clicked.connect(self.load_hardware)
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self.load_hardware()
        return page

    def load_hardware(self):
        self.summary = system.summary()
        cpu = self.summary["cpu"]
        mem = self.summary["memory"]
        rows = [f"<h2>Processor</h2><p><b>{cpu.model}</b><br>"
                f"{cpu.cores} cores / {cpu.threads} threads · {cpu.architecture}<br>"
                f"Current clock: {cpu.max_mhz:.0f} MHz</p>",
                f"<h2>Memory</h2><p>{util.human_bytes(mem.total)} RAM · "
                f"{util.human_bytes(mem.swap_total)} swap</p>",
                "<h2>Graphics</h2>"]
        for g in self.summary["gpus"]:
            rows.append(f"<p><b>{g.vendor} {g.model}</b><br>PCI {g.pci_id} · "
                        f"kernel driver {g.kernel_module or 'none'}</p>")
        if not self.summary["gpus"]:
            rows.append("<p>No PCI display device detected.</p>")
        if self.summary["renderer"]:
            rows.append(f"<p>OpenGL renderer: {self.summary['renderer']}</p>")
        rows.append("<h2>Storage</h2><table cellspacing='6'>")
        for d in self.summary["disks"]:
            if d.mountpoint:
                rows.append(f"<tr><td>{d.mountpoint}</td><td>{d.name}</td><td>{d.fstype}</td>"
                            f"<td>{util.human_bytes(d.used)} / {util.human_bytes(d.used + d.free)}</td></tr>")
        rows.append("</table><h2>Network</h2>")
        for n in self.summary["network"]:
            rows.append(f"<p><b>{n.interface}</b> · {n.connection or n.state} · "
                        f"{n.ipv4 or 'no IPv4'} · {n.mac}</p>")
        temps = self.summary["temperatures"]
        if temps:
            rows.append("<h2>Temperatures</h2>")
            for t in temps[:12]:
                rows.append(f"<p>{t.label or 'sensor'}: {t.celsius:.1f} °C</p>")
        self.hw_view.setHtml("".join(rows))

    # ------------------------------------------------------------- storage
    def page_storage(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 16, 18, 16)
        self.disk_table = QTableWidget(0, 6)
        self.disk_table.setHorizontalHeaderLabels(
            ["Mount", "Device", "Filesystem", "Size", "Used", "Free"])
        self.disk_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.disk_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        lay.addWidget(self.disk_table, 1)
        row = QHBoxLayout()
        b = qt.button("Refresh", primary=True)
        b.clicked.connect(self.load_disks)
        row.addWidget(b)
        gparted = qt.button("Open Partition Manager")
        gparted.clicked.connect(lambda: subprocess.Popen(["partitionmanager"]))
        row.addWidget(gparted)
        row.addStretch(1)
        lay.addLayout(row)
        self.load_disks()
        return page

    def load_disks(self):
        disks = [d for d in system.disks() if d.mountpoint]
        self.disk_table.setRowCount(len(disks))
        for i, d in enumerate(disks):
            total = d.used + d.free
            vals = [d.mountpoint, d.name, d.fstype, util.human_bytes(total),
                    util.human_bytes(d.used), util.human_bytes(d.free)]
            for j, v in enumerate(vals):
                self.disk_table.setItem(i, j, QTableWidgetItem(v))

    # ------------------------------------------------------------ services
    def page_services(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 16, 18, 16)
        row = QHBoxLayout()
        self.svc_filter = QLineEdit()
        self.svc_filter.setPlaceholderText("Filter services…")
        self.svc_filter.textChanged.connect(self.filter_services)
        row.addWidget(self.svc_filter, 1)
        b = qt.button("Refresh")
        b.clicked.connect(self.load_services)
        row.addWidget(b)
        lay.addLayout(row)
        self.svc_table = QTableWidget(0, 4)
        self.svc_table.setHorizontalHeaderLabels(["Service", "Active", "State", "Description"])
        self.svc_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.svc_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.svc_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        lay.addWidget(self.svc_table, 1)
        row2 = QHBoxLayout()
        start = qt.button("Start")
        start.clicked.connect(lambda: self.service_action("service-start"))
        row2.addWidget(start)
        stop = qt.button("Stop", danger=True)
        stop.clicked.connect(lambda: self.service_action("service-stop"))
        row2.addWidget(stop)
        enable = qt.button("Enable at boot")
        enable.clicked.connect(lambda: self.service_action("service-enable"))
        row2.addWidget(enable)
        disable = qt.button("Disable at boot")
        disable.clicked.connect(lambda: self.service_action("service-disable"))
        row2.addWidget(disable)
        row2.addStretch(1)
        note = qt.label("Only core system services are exposed by the Aureon helper.", "Muted")
        row2.addWidget(note)
        lay.addLayout(row2)
        self.load_services()
        return page

    def load_services(self):
        svcs = system.services()
        self.svc_table.setRowCount(len(svcs))
        for i, s in enumerate(svcs):
            self.svc_table.setItem(i, 0, QTableWidgetItem(s["unit"]))
            self.svc_table.setItem(i, 1, QTableWidgetItem(s["active"]))
            self.svc_table.setItem(i, 2, QTableWidgetItem(s["sub"]))
            self.svc_table.setItem(i, 3, QTableWidgetItem(s["description"]))

    def filter_services(self, text):
        text = text.lower()
        for row in range(self.svc_table.rowCount()):
            item = self.svc_table.item(row, 0)
            self.svc_table.setRowHidden(row, bool(text and text not in item.text().lower()))

    def service_action(self, action: str):
        row = self.svc_table.currentRow()
        if row < 0:
            return
        unit = self.svc_table.item(row, 0).text()
        if unit not in {"NetworkManager.service", "bluetooth.service", "ufw.service",
                        "apparmor.service", "cups.service", "systemd-timesyncd.service",
                        "power-profiles-daemon.service", "fwupd.service"}:
            qt.info(self, "Protected service",
                    "This service is not in the Aureon helper whitelist. Use the terminal "
                    "with administrator rights if you really need to change it.")
            return

        def run_action():
            code, out, err = util.run(
                util.privileged_command([HELPER, action, unit]), timeout=120)
            return code, (out + err).strip()

        qt.show_output(self, f"{action.replace('-', ' ').title()}: {unit}", run_action,
                       lambda c, m: self.load_services())

    # ------------------------------------------------------------- startup
    def page_startup(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 16, 18, 16)
        note = qt.label("Applications listed here start with your desktop session. "
                        "Changes are written to ~/.config/autostart.", "Muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.startup_table = QTableWidget(0, 3)
        self.startup_table.setHorizontalHeaderLabels(["Application", "Command", "Enabled"])
        self.startup_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.startup_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        lay.addWidget(self.startup_table, 1)
        row = QHBoxLayout()
        b = qt.button("Refresh")
        b.clicked.connect(self.load_startup)
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self.startup_table.cellDoubleClicked.connect(self.toggle_startup)
        self.load_startup()
        return page

    def load_startup(self):
        apps = system.startup_apps()
        self.startup_table.setRowCount(len(apps))
        for i, app in enumerate(apps):
            self.startup_table.setItem(i, 0, QTableWidgetItem(app["name"]))
            self.startup_table.setItem(i, 1, QTableWidgetItem(app["exec"]))
            item = QTableWidgetItem("Yes" if app["enabled"] else "No")
            item.setData(Qt.ItemDataRole.UserRole, app)
            self.startup_table.setItem(i, 2, item)

    def toggle_startup(self, row, col):
        item = self.startup_table.item(row, 2)
        if not item:
            return
        app = item.data(Qt.ItemDataRole.UserRole)
        new_state = not app["enabled"]
        system.set_startup_enabled(app, new_state)
        app["enabled"] = new_state
        item.setText("Yes" if new_state else "No")
        item.setData(Qt.ItemDataRole.UserRole, app)

    # --------------------------------------------------------- diagnostics
    def page_diagnostics(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.addWidget(qt.label("Troubleshooting", "Section"))
        note = qt.label("Run read-only checks and safe repairs. Nothing here deletes personal data.",
                        "Muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        grid = QGridLayout()
        grid.setSpacing(10)
        buttons = [
            ("Run system doctor", self.run_doctor),
            ("Verify package database", self.verify_packages),
            ("Configure pending packages", self.configure_packages),
            ("Fix broken dependencies", self.fix_packages),
            ("View system log", self.view_log),
            ("Filesystem check guidance", self.fsck_help),
            ("Snapshot / rollback guidance", self.snapshot_help),
        ]
        for i, (text, fn) in enumerate(buttons):
            b = qt.button(text)
            b.setMinimumHeight(42)
            b.clicked.connect(fn)
            grid.addWidget(b, i // 3, i % 3)
        lay.addLayout(grid)
        self.diag_output = QTextBrowser()
        lay.addWidget(self.diag_output, 1)
        return page

    def run_doctor(self):
        def action():
            code, out, err = util.run(["aureon", "doctor"], timeout=300)
            return code, (out + err)
        qt.show_output(self, "System doctor", action)

    def verify_packages(self):
        qt.show_output(self, "Package database check", self.apt.check)

    def configure_packages(self):
        if qt.confirm(self, "Configure pending packages",
                      "Run dpkg --configure -a? This finishes interrupted package installations."):
            qt.show_output(self, "Configuring packages", self.apt.configure_pending)

    def fix_packages(self):
        if qt.confirm(self, "Fix dependencies",
                      "Run apt-get -f install? This may install or remove packages to repair "
                      "a broken dependency chain."):
            qt.show_output(self, "Repairing dependencies", self.apt.fix)

    def view_log(self):
        util.launch_terminal("journalctl -b -p warning --no-pager | less")

    def fsck_help(self):
        qt.info(self, "Filesystem check",
                "Filesystems are checked automatically at boot when needed. For a manual check:\n\n"
                "1. Boot the Aureon live ISO.\n"
                "2. Open Konsole.\n"
                "3. Run: sudo fsck -f /dev/nvme0n1p2 (use your actual root partition).\n\n"
                "Never run fsck on a mounted read-write filesystem.")

    def snapshot_help(self):
        qt.info(self, "Snapshots and rollback",
                "If you installed with Btrfs, Aureon includes Snapper.\n\n"
                "Create a snapshot:  sudo snapper -c root create --description before-change\n"
                "List snapshots:     sudo snapper -c root list\n"
                "Rollback guidance:  docs/troubleshooting.md#btrfs-rollback\n\n"
                "ext4 installations can use Timeshift after installing it from the Software Center.")


def main() -> int:
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Aureon System Manager")
    app.setDesktopFileName("com.canyonlakelabs.aureon.system")
    qt.apply_style(app)
    win = SystemManager()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
