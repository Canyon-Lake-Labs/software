#!/usr/bin/python3
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Aureon Update Manager — security updates, history, repositories, verification."""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, "/usr/lib/python3/dist-packages")

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QHeaderView,
                               QLabel, QMainWindow, QPushButton, QTabWidget,
                               QTableWidget, QTableWidgetItem, QTextBrowser,
                               QVBoxLayout, QWidget)

from aureonlib import util
from aureonlib import apt as aptmod
from aureonlib import qt


class UpdateManager(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Aureon Update Manager")
        self.resize(1040, 700)
        self.apt = aptmod.Apt()
        self.upgrades = []
        self.last_check = "never"

        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(qt.header("Update Manager",
                                "Security updates, package upgrades, and repository status"))

        top = QFrame()
        top.setObjectName("Card")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(20, 14, 20, 14)
        self.status = qt.label("Checking…", "Big")
        tl.addWidget(self.status)
        tl.addStretch(1)
        self.security = qt.label("", "Gold")
        tl.addWidget(self.security)
        lay.addWidget(top)

        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)
        self.tabs.addTab(self.page_updates(), "Updates")
        self.tabs.addTab(self.page_history(), "History")
        self.tabs.addTab(self.page_repos(), "Repositories")
        self.tabs.addTab(self.page_verify(), "Verification")
        self.tabs.addTab(self.page_guidance(), "Rollback")

        QTimer.singleShot(300, self.check)

    # ------------------------------------------------------------- updates
    def page_updates(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 16, 18, 16)
        row = QHBoxLayout()
        b = qt.button("Check for updates", primary=True)
        b.clicked.connect(self.check)
        row.addWidget(b)
        refresh = qt.button("Refresh package lists")
        refresh.clicked.connect(self.refresh_lists)
        row.addWidget(refresh)
        install = qt.button("Install updates", primary=True)
        install.clicked.connect(self.install)
        row.addWidget(install)
        full = qt.button("Full upgrade")
        full.clicked.connect(lambda: self.upgrade(full=True))
        row.addWidget(full)
        row.addStretch(1)
        self.last = qt.label("", "Muted")
        row.addWidget(self.last)
        lay.addLayout(row)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Package", "Installed", "Available", "Security", "Source"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        lay.addWidget(self.table, 1)
        self.notice = qt.label("", "Muted")
        self.notice.setWordWrap(True)
        lay.addWidget(self.notice)
        return page

    def check(self):
        from PySide6.QtWidgets import QApplication
        self.status.setText("Checking for updates…")
        QApplication.processEvents()
        try:
            ups = self.apt.upgradable()
        except Exception as exc:
            self.status.setText(f"Could not check for updates: {exc}")
            return
        rows = [(p.name, p.installed_version, p.version, p.is_security,
                 p.origin or "Debian") for p in ups]
        self.upgrades = rows
        security = sum(1 for r in rows if r[3])
        self.status.setText("System is up to date" if not rows
                            else f"{len(rows)} update(s) available")
        self.security.setText(f"{security} security update(s)" if security else "")
        self.last.setText("Last checked: " + time.strftime("%H:%M"))
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, value in enumerate(row[:5]):
                if j == 3:
                    value = "Yes" if value else ""
                self.table.setItem(i, j, QTableWidgetItem(str(value)))
        self.notice.setText(
            "Security updates are applied automatically by unattended-upgrades. "
            "Installing here applies everything currently available, including feature updates."
            if rows else "No updates are waiting. Security updates will continue automatically.")

    def refresh_lists(self):
        def finished(c, m):
            self.apt.reload()
            self.check()
        qt.show_output(self, "Refreshing package lists", self.apt.update, finished)

    def install(self):
        if not self.upgrades:
            qt.info(self, "Update Manager", "There are no updates to install.")
            return
        if not qt.confirm(self, "Install updates",
                          f"Install {len(self.upgrades)} update(s) now?\n\n"
                          "Do not power off the computer during the update."):
            return
        def finished(c, m):
            self.apt.reload()
            self.check()
        qt.show_output(self, "Installing updates", lambda: self.apt.upgrade(full=True), finished)

    def upgrade(self, full=False):
        if not qt.confirm(self, "Full upgrade",
                          "A full upgrade can install new dependencies and remove obsolete "
                          "packages. Continue?"):
            return
        def finished(c, m):
            self.apt.reload()
            self.check()
        qt.show_output(self, "Full upgrade", lambda: self.apt.upgrade(full=True), finished)

    # ------------------------------------------------------------- history
    def page_history(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 16, 18, 16)
        self.history = QTableWidget(0, 3)
        self.history.setHorizontalHeaderLabels(["Date", "Action", "Details"])
        self.history.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.history.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        lay.addWidget(self.history, 1)
        b = qt.button("Reload history")
        b.clicked.connect(self.load_history)
        lay.addWidget(b)
        self.load_history()
        return page

    def load_history(self):
        entries = self.apt.history(80)
        self.history.setRowCount(len(entries))
        for i, e in enumerate(entries):
            action = e.get("Commandline", "")
            detail = " · ".join(x for x in (
                ("Install: " + e["Install"]) if e.get("Install") else "",
                ("Upgrade: " + e["Upgrade"]) if e.get("Upgrade") else "",
                ("Remove: " + e["Remove"]) if e.get("Remove") else "") if x)
            self.history.setItem(i, 0, QTableWidgetItem(e.get("Start-Date", "")))
            self.history.setItem(i, 1, QTableWidgetItem(action))
            self.history.setItem(i, 2, QTableWidgetItem(detail[:400]))

    # --------------------------------------------------------- repositories
    def page_repos(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 16, 18, 16)
        note = qt.label("Aureon uses Debian's signed repositories plus the signed Aureon archive. "
                        "Proprietary components remain opt-in.", "Muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.repo_view = QTextBrowser()
        lay.addWidget(self.repo_view, 1)
        row = QHBoxLayout()
        b = qt.button("Reload")
        b.clicked.connect(self.load_repos)
        row.addWidget(b)
        edit = qt.button("Open sources in Kate (administrator)")
        edit.clicked.connect(self.edit_sources)
        row.addWidget(edit)
        row.addStretch(1)
        lay.addLayout(row)
        self.load_repos()
        return page

    def load_repos(self):
        rows = ["<h2>APT sources</h2>"]
        for src in self.apt.sources():
            state = "enabled" if src.get("enabled", True) else "disabled"
            rows.append(f"<h3>{src['file']} <span style='color:#8FA3B8'>({state})</span></h3>")
            if src["uris"]:
                rows.append(f"<p>{' '.join(src['uris'])}<br>{' '.join(src['suites'])} "
                            f"{' '.join(src['components'])}</p>")
        rows.append("<h2>Package verification</h2>"
                    "<p>APT verifies repository metadata with GnuPG. The Aureon archive key is "
                    "installed at <code>/usr/share/keyrings/aureon-archive-keyring.gpg</code>.</p>")
        self.repo_view.setHtml("".join(rows))

    def edit_sources(self):
        path = "/etc/apt/sources.list.d/debian.sources"
        cmd = util.privileged_command(["kate", path])
        try:
            subprocess.Popen(cmd)
        except OSError as exc:
            qt.error(self, "Could not open editor", str(exc))

    # --------------------------------------------------------- verification
    def page_verify(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 16, 18, 16)
        note = qt.label("Verify package integrity, signatures, and dependency consistency.",
                        "Muted")
        lay.addWidget(note)
        row = QHBoxLayout()
        b = qt.button("Verify package database", primary=True)
        b.clicked.connect(self.verify)
        row.addWidget(b)
        b2 = qt.button("Simulate upgrade")
        b2.clicked.connect(self.simulate)
        row.addWidget(b2)
        b3 = qt.button("Check repository signatures")
        b3.clicked.connect(self.check_signatures)
        row.addWidget(b3)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(qlabel := qt.label("", "Muted"))
        qlabel.setWordWrap(True)
        qlabel.setText("APT refuses to install packages when a repository signature is invalid. "
                       "Use the buttons above to inspect the current state.")
        lay.addStretch(1)
        return page

    def verify(self):
        qt.show_output(self, "Verifying packages", self.apt.check)

    def simulate(self):
        def action():
            code, out, err = util.run(["apt-get", "-s", "full-upgrade"], timeout=300)
            return code, (out + err)
        qt.show_output(self, "Simulated upgrade", action)

    def check_signatures(self):
        qt.show_output(self, "Repository signature check", self.apt.update)

    # ------------------------------------------------------------- guidance
    def page_guidance(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 16, 18, 16)
        view = QTextBrowser()
        view.setOpenExternalLinks(True)
        view.setHtml("""
        <h2>If an update causes a problem</h2>
        <p>Aureon does not automatically roll back packages. Recover deliberately:</p>
        <ol>
          <li><b>Read the error.</b> The Update Manager and <code>aureon doctor</code> show the
              exact failing package. Most failures are a full disk or an interrupted download.</li>
          <li><b>Repair package state.</b> Run <code>sudo dpkg --configure -a</code> and
              <code>sudo apt-get -f install</code>.</li>
          <li><b>Reinstall one package.</b> <code>sudo apt-get install --reinstall &lt;package&gt;</code>.</li>
          <li><b>Btrfs snapshots.</b> If you chose Btrfs, Snapper snapshots can be listed with
              <code>sudo snapper -c root list</code>. Boot the live ISO to roll back from a
              snapshot; never roll back a mounted root filesystem.</li>
          <li><b>Kernel fallback.</b> Hold Shift during boot (BIOS) or use the GRUB menu to select
              the previous kernel.</li>
          <li><b>Ask for help.</b> Include <code>aureon doctor</code> output and
              <code>/var/log/apt/history.log</code> in your report.</li>
        </ol>
        <p>Security updates should not be postponed indefinitely. If a security update breaks
        hardware support, report it and pin only the affected package with
        <code>apt-mark hold &lt;package&gt;</code>.</p>
        """)
        lay.addWidget(view, 1)
        return page


def main() -> int:
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Aureon Update Manager")
    app.setDesktopFileName("com.canyonlakelabs.aureon.updates")
    qt.apply_style(app)
    win = UpdateManager()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
