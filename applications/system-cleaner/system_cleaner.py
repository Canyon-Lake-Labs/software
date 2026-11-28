#!/usr/bin/python3
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Aureon System Cleaner — conservative, allow-listed cache cleanup."""
from __future__ import annotations

import sys

sys.path.insert(0, "/usr/lib/python3/dist-packages")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QHBoxLayout, QHeaderView,
                               QLabel, QMainWindow, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from aureonlib import cleaner, util
from aureonlib import qt


class CleanerApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Aureon System Cleaner")
        self.resize(1040, 700)
        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(qt.header("System Cleaner",
                                "Only allow-listed caches. No documents, settings, or arbitrary paths."))
        body = QWidget()
        lay.addWidget(body, 1)
        content = QVBoxLayout(body)
        content.setContentsMargins(22, 18, 22, 18)
        content.setSpacing(10)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Clean", "Location", "Size", "Description"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setDefaultSectionSize(38)
        content.addWidget(self.table, 1)
        row = QHBoxLayout()
        scan = qt.button("Scan again", primary=True)
        scan.clicked.connect(self.scan)
        row.addWidget(scan)
        clean = qt.button("Clean selected")
        clean.clicked.connect(self.clean)
        row.addWidget(clean)
        row.addStretch(1)
        content.addLayout(row)
        self.status = qt.label("", "Muted")
        self.status.setWordWrap(True)
        content.addWidget(self.status)
        content.addWidget(qt.label("System caches (APT, journal) require administrator authentication. "
                                   "The cleaner never follows symlinks outside the listed directories.", "Muted"))
        self.checks = []
        self.scan()

    def scan(self):
        targets = cleaner.targets()
        self.checks = []
        self.table.setRowCount(len(targets))
        for i, t in enumerate(targets):
            cb = QCheckBox()
            cb.setChecked(t.size > 0)
            cb.setEnabled(t.available)
            self.checks.append((cb, t))
            holder = QWidget()
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(6, 0, 6, 0)
            hl.addWidget(cb)
            self.table.setCellWidget(i, 0, holder)
            self.table.setItem(i, 1, QTableWidgetItem(t.path))
            self.table.setItem(i, 2, QTableWidgetItem(util.human_bytes(t.size)))
            self.table.setItem(i, 3, QTableWidgetItem(t.description))
        total = sum(t.size for t in targets)
        self.status.setText(f"Scanned allow-listed locations: {util.human_bytes(total)} reclaimable. "
                            "Nothing has been deleted.")

    def clean(self):
        keys = [t.key for cb, t in self.checks if cb.isChecked()]
        if not keys:
            qt.info(self, "Nothing selected", "Select at least one cache to clean.")
            return
        total = sum(t.size for cb, t in self.checks if cb.isChecked())
        if not qt.confirm(self, "Clean selected caches",
                          f"Delete {util.human_bytes(total)} from the selected allow-listed caches?\n\n"
                          "This cannot be undone. Documents, downloads, settings, snapshots, and "
                          "package databases are not touched."):
            return
        self.status.setText("Cleaning…")
        QApplication.processEvents()

        def done(code, text):
            self.status.setText("Cleanup finished." if code == 0 else "Cleanup finished with warnings.")
            qt.show_output(self, "Cleanup result", lambda: (code, str(text)))
            self.scan()

        qt.run_async(lambda: cleaner.clean(keys), done)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Aureon System Cleaner")
    qt.apply_style(app)
    window = CleanerApp()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
