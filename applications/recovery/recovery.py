#!/usr/bin/python3
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Aureon Recovery — diagnostics and safe repair actions."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, "/usr/lib/python3/dist-packages")

from PySide6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QLabel,
                               QMainWindow, QPushButton, QTabWidget,
                               QTextBrowser, QVBoxLayout, QWidget)

from aureonlib import recovery, util
from aureonlib import qt


class RecoveryApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Aureon Recovery")
        self.resize(1080, 760)
        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(qt.header("Recovery",
                                "Diagnostics, bootloader refresh, packages, snapshots, and logs"))
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)
        self.tabs.addTab(self.page_checks(), "System checks")
        self.tabs.addTab(self.page_repair(), "Repair actions")
        self.tabs.addTab(self.page_snapshots(), "Snapshots & boot")
        self.tabs.addTab(self.page_logs(), "Logs")
        self.refresh_checks()

    def page_checks(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        self.checks_view = QTextBrowser()
        lay.addWidget(self.checks_view, 1)
        row = QHBoxLayout()
        b = qt.button("Run checks", primary=True)
        b.clicked.connect(self.refresh_checks)
        row.addWidget(b)
        save = qt.button("Save diagnostic report…")
        save.clicked.connect(self.save_report)
        row.addWidget(save)
        row.addStretch(1)
        lay.addLayout(row)
        return page

    def page_repair(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        note = qt.label("These actions require administrator authentication. None of them "
                        "formats a disk, deletes user data, or disables security. "
                        "Aureon never runs them automatically.", "Muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        for title, desc, fn in (
            ("Refresh GRUB configuration", "Regenerate /boot/grub/grub.cfg using the Aureon theme.",
             recovery.repair_grub),
            ("Rebuild initramfs", "Run update-initramfs for all installed kernels.",
             recovery.rebuild_initramfs),
            ("Repair package database", "Run dpkg --configure -a and apt-get -f install.",
             recovery.repair_packages),
            ("Restart NetworkManager", "Restart the network service without rebooting.",
             recovery.restart_network),
        ):
            card = qt.card()
            cl = QVBoxLayout(card)
            cl.setContentsMargins(16, 12, 16, 12)
            cl.addWidget(qt.label(title, "Section"))
            d = qt.label(desc, "Muted")
            d.setWordWrap(True)
            cl.addWidget(d)
            b = qt.button(title)
            b.clicked.connect(lambda _=False, f=fn, t=title: self.run_action(t, f))
            cl.addWidget(b)
            lay.addWidget(card)
        lay.addStretch(1)
        return page

    def page_snapshots(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        self.snapshot_view = QTextBrowser()
        lay.addWidget(self.snapshot_view, 1)
        row = QHBoxLayout()
        b = qt.button("Refresh", primary=True)
        b.clicked.connect(self.load_snapshots)
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        return page

    def page_logs(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        self.log_view = QTextBrowser()
        lay.addWidget(self.log_view, 1)
        row = QHBoxLayout()
        b = qt.button("Load warnings", primary=True)
        b.clicked.connect(self.load_logs)
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        return page

    def refresh_checks(self):
        self.checks_view.setHtml("<p>Running diagnostics…</p>")
        QApplication.processEvents()

        def work():
            checks = recovery.checks()
            rows = ["<h2>System checks</h2>"]
            for c in checks:
                color = {"ok": "#5eead4", "warn": "#f0c674", "error": "#ff8c8c",
                         "info": "#8fa3b8"}.get(c.status, "#e6edf3")
                rows.append(f"<h3 style='color:{color}'>{c.label}: {c.status.upper()}</h3>"
                            f"<pre>{c.detail}</pre>")
            return 0, "".join(rows)

        def done(code, text):
            self.checks_view.setHtml(str(text))

        qt.run_async(work, done)

    def run_action(self, title: str, fn):
        if not qt.confirm(self, title,
                          f"Run '{title}' now?\n\nAdministrator authentication may be required."):
            return
        qt.show_output(self, title, fn, lambda *_: self.refresh_checks())

    def load_snapshots(self):
        def work():
            return 0, (recovery.snapshots() + "\n\n" + recovery.boot_entries())

        def done(code, text):
            self.snapshot_view.setPlainText(str(text))

        qt.run_async(work, done)

    def load_logs(self):
        def work():
            return 0, recovery.logs()

        def done(code, text):
            self.log_view.setPlainText(str(text))

        qt.run_async(work, done)

    def save_report(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save diagnostic report",
                                              str(Path.home() / "aureon-diagnostics.txt"),
                                              "Text files (*.txt)")
        if not path:
            return
        text = self.checks_view.toPlainText()
        try:
            Path(path).write_text(text)
            qt.info(self, "Report saved", path)
        except OSError as exc:
            qt.error(self, "Could not save report", str(exc))


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Aureon Recovery")
    qt.apply_style(app)
    window = RecoveryApp()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
