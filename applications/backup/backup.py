#!/usr/bin/python3
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Aureon Backup — user-data archives with tar and zstd."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, "/usr/lib/python3/dist-packages")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QFileDialog, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMainWindow,
                               QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from aureonlib import backup, util
from aureonlib import qt


COMMON = [
    ("Documents", "Documents"),
    ("Pictures", "Pictures"),
    ("Music", "Music"),
    ("Videos", "Videos"),
    ("Desktop", "Desktop"),
    ("Downloads", "Downloads"),
]


class BackupApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Aureon Backup")
        self.resize(1080, 740)
        self.extra: list[Path] = []
        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(qt.header("Backup",
                                "Create and restore ordinary .tar.zst archives — no cloud, no hidden copies"))
        body = QWidget()
        lay.addWidget(body, 1)
        content = QVBoxLayout(body)
        content.setContentsMargins(22, 18, 22, 18)
        content.setSpacing(12)

        content.addWidget(qt.label("Folders to include", "Section"))
        self.checks: list[QCheckBox] = []
        for label, folder in COMMON:
            p = Path.home() / folder
            cb = QCheckBox(f"{label}  ({p})")
            cb.setChecked(p.exists())
            cb.setEnabled(p.exists())
            cb.toggled.connect(self.update_estimate)
            self.checks.append(cb)
            content.addWidget(cb)
        row = QHBoxLayout()
        add = qt.button("Add another folder…")
        add.clicked.connect(self.add_folder)
        row.addWidget(add)
        self.extra_label = qt.label("", "Muted")
        self.extra_label.setWordWrap(True)
        row.addWidget(self.extra_label, 1)
        content.addLayout(row)

        content.addWidget(qt.label("Destination", "Section"))
        row = QHBoxLayout()
        self.destination = QLineEdit(str(backup.default_destination()))
        row.addWidget(self.destination, 1)
        browse = qt.button("Browse…")
        browse.clicked.connect(self.browse_destination)
        row.addWidget(browse)
        content.addLayout(row)
        self.estimate_label = qt.label("Estimated source size: —", "Muted")
        content.addWidget(self.estimate_label)
        row = QHBoxLayout()
        create = qt.button("Create backup", primary=True)
        create.clicked.connect(self.create_backup)
        row.addWidget(create)
        refresh = qt.button("Refresh archive list")
        refresh.clicked.connect(self.load_archives)
        row.addWidget(refresh)
        row.addStretch(1)
        content.addLayout(row)

        content.addWidget(qt.label("Archives", "Section"))
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Archive", "Size", "Created"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.cellDoubleClicked.connect(self.verify_selected)
        content.addWidget(self.table, 1)
        row = QHBoxLayout()
        verify = qt.button("Verify selected")
        verify.clicked.connect(self.verify_selected)
        row.addWidget(verify)
        restore = qt.button("Restore selected…")
        restore.clicked.connect(self.restore_selected)
        row.addWidget(restore)
        row.addStretch(1)
        content.addLayout(row)
        note = qt.label("Archives are owned by your user. Restoration writes into a folder you choose "
                        "and refuses to extract directly into /. Test a restore before relying on it.", "Muted")
        note.setWordWrap(True)
        content.addWidget(note)
        self.update_estimate()
        self.load_archives()

    def sources(self) -> list[str]:
        out = []
        for cb in self.checks:
            if cb.isChecked():
                text = cb.text()
                if "(" in text and text.endswith(")"):
                    out.append(text.rsplit("(", 1)[1][:-1])
        out.extend(str(p) for p in self.extra)
        return out

    def add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Add folder to backup", str(Path.home()))
        if folder:
            p = Path(folder)
            if p not in self.extra:
                self.extra.append(p)
            self.extra_label.setText("\n".join(str(x) for x in self.extra))
            self.update_estimate()

    def browse_destination(self):
        folder = QFileDialog.getExistingDirectory(self, "Backup destination",
                                                  self.destination.text() or str(Path.home()))
        if folder:
            self.destination.setText(folder)
            self.load_archives()

    def update_estimate(self):
        try:
            size = backup.estimate(self.sources())
            self.estimate_label.setText(f"Estimated source size: {util.human_bytes(size)} "
                                        "(compressed archive may be smaller)")
        except Exception:
            self.estimate_label.setText("Estimated source size: unavailable")

    def load_archives(self):
        archives = backup.list_archives(self.destination.text())
        self.table.setRowCount(len(archives))
        for i, a in enumerate(archives):
            for j, value in enumerate((a.path, util.human_bytes(a.size), a.modified)):
                self.table.setItem(i, j, QTableWidgetItem(str(value)))

    def create_backup(self):
        sources = self.sources()
        if not sources:
            qt.error(self, "Nothing selected", "Select at least one folder.")
            return
        dest = self.destination.text().strip()
        if not dest:
            qt.error(self, "No destination", "Choose a destination folder.")
            return
        label = Path(sources[0]).name
        if not qt.confirm(self, "Create backup",
                          f"Create an archive of {len(sources)} folder(s) in:\n{dest}\n\n"
                          f"Estimated source size: {self.estimate_label.text().split(': ')[-1]}"):
            return

        def done(code, text):
            if code == 0:
                qt.info(self, "Backup complete", text or "Archive created.")
                self.load_archives()
            else:
                qt.error(self, "Backup failed", text or "tar returned an error")

        qt.show_output(self, "Creating backup",
                       lambda: backup.create(sources, dest, label), done)

    def selected_archive(self) -> str:
        row = self.table.currentRow()
        if row < 0:
            return ""
        item = self.table.item(row, 0)
        return item.text() if item else ""

    def verify_selected(self, *_):
        archive = self.selected_archive()
        if not archive:
            qt.info(self, "Select an archive", "Select an archive in the table first.")
            return
        qt.show_output(self, "Verify archive", lambda: backup.verify(archive))

    def restore_selected(self):
        archive = self.selected_archive()
        if not archive:
            qt.info(self, "Select an archive", "Select an archive in the table first.")
            return
        target = QFileDialog.getExistingDirectory(self, "Restore into folder",
                                                  str(Path.home() / "Aureon Restore"))
        if not target:
            return
        if not qt.confirm(self, "Restore archive",
                          f"Extract:\n{archive}\n\ninto:\n{target}\n\n"
                          "Existing files with the same names may be overwritten."):
            return
        qt.show_output(self, "Restoring backup",
                       lambda: backup.restore(archive, target))


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Aureon Backup")
    qt.apply_style(app)
    window = BackupApp()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
