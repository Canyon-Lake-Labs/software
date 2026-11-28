#!/usr/bin/python3
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Aureon Software Center — browse, inspect, install, and remove software.

APT and Flatpak are real backends; there is no invented package layer.
"""
from __future__ import annotations

import html
import json
import sys
from pathlib import Path

sys.path.insert(0, "/usr/lib/python3/dist-packages")

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMainWindow, QPushButton, QSplitter, QTabWidget,
                               QTextBrowser, QVBoxLayout, QWidget)

from aureonlib import DOCS_URL, util
from aureonlib import apt as aptmod
from aureonlib import flatpak
from aureonlib import qt

SOURCES = {
    "All sources": "",
    "Aureon official": "aureon",
    "Debian": "debian",
    "Proprietary / non-free": "nonfree",
    "Third-party": "thirdparty",
}

def _source_kind(pkg) -> str:
    """Classify packages without hiding where they actually come from."""
    section = (getattr(pkg, "section", "") or "").lower()
    origin = (getattr(pkg, "origin", "") or "").lower()
    name = getattr(pkg, "name", "")
    if name.startswith("aureon-"):
        return "aureon"
    if "non-free" in section or "non-free" in origin:
        return "nonfree"
    if origin and not any(x in origin for x in ("debian", "aureon")):
        return "thirdparty"
    return "debian"


CATEGORIES = {
    "All categories": "",
    "Games & emulation": "games",
    "Graphics": "graphics",
    "Internet": "net",
    "Multimedia": "sound",
    "Office": "office",
    "Development": "devel",
    "System": "admin",
    "Utilities": "utils",
}


class SoftwareCenter(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Aureon Software Center")
        self.resize(1140, 740)
        self.apt = aptmod.Apt()
        self.current = None
        self.flat_current = None

        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(qt.header("Software Center",
                                "Debian APT packages and optional Flatpak applications"))

        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)
        self.tabs.addTab(self.build_apt_tab(), "APT packages")
        self.tabs.addTab(self.build_flatpak_tab(), "Flatpak")

        self.status = QLabel("Ready.")
        self.status.setObjectName("Muted")
        self.status.setContentsMargins(18, 6, 18, 10)
        lay.addWidget(self.status)

        QTimer.singleShot(250, self.load_initial)

    # ------------------------------------------------------------ APT tab
    def build_apt_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)

        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search packages by name or description…")
        self.search.returnPressed.connect(self.run_search)
        self.search.textChanged.connect(self._search_debounce)
        row.addWidget(self.search, 1)
        self.category = QComboBox()
        for name in CATEGORIES:
            self.category.addItem(name)
        self.category.currentTextChanged.connect(lambda _: self.run_search())
        row.addWidget(self.category)
        self.source_filter = QComboBox()
        for name in SOURCES:
            self.source_filter.addItem(name)
        self.source_filter.currentTextChanged.connect(lambda _: self.run_search())
        row.addWidget(self.source_filter)
        go = qt.button("Search", primary=True)
        go.clicked.connect(self.run_search)
        row.addWidget(go)
        lay.addLayout(row)

        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.results = QListWidget()
        self.results.currentItemChanged.connect(self.show_apt_details)
        ll.addWidget(self.results)
        self.result_count = qt.label("", "Muted")
        ll.addWidget(self.result_count)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.details = QTextBrowser()
        self.details.setOpenExternalLinks(True)
        rl.addWidget(self.details, 1)
        btns = QHBoxLayout()
        self.install_btn = qt.button("Install", primary=True)
        self.install_btn.clicked.connect(self.install_selected)
        self.install_btn.setEnabled(False)
        btns.addWidget(self.install_btn)
        self.remove_btn = qt.button("Remove", danger=True)
        self.remove_btn.clicked.connect(self.remove_selected)
        self.remove_btn.setEnabled(False)
        btns.addWidget(self.remove_btn)
        self.install_btn.setEnabled(False)
        btns.addStretch(1)
        refresh = qt.button("Refresh package lists")
        refresh.clicked.connect(self.refresh_lists)
        btns.addWidget(refresh)
        rl.addLayout(btns)
        split.addWidget(right)
        split.setSizes([560, 540])
        lay.addWidget(split, 1)
        return page

    def _search_debounce(self):
        if not hasattr(self, "_timer"):
            self._timer = QTimer(self)
            self._timer.setSingleShot(True)
            self._timer.setInterval(450)
            self._timer.timeout.connect(self.run_search)
        self._timer.start()

    def load_initial(self):
        self.status.setText("Loading package index…")
        QApplication.processEvents()
        try:
            self.apt._index()
        except Exception as exc:
            self.status.setText(f"Could not read the package index: {exc}")
            return
        self.run_search()

    def run_search(self):
        query = self.search.text().strip()
        section = CATEGORIES.get(self.category.currentText(), "")
        source = SOURCES.get(self.source_filter.currentText(), "")
        self.status.setText("Searching…")
        QApplication.processEvents()
        self.results.clear()
        try:
            matches = self.apt.search(query, section, limit=400)
        except Exception as exc:
            self.status.setText(f"Search failed: {exc}")
            return
        if source:
            matches = [p for p in matches if _source_kind(p) == source]
        matches = matches[:220]
        for pkg in matches:
            text = pkg.name if not (pkg.installed or pkg.is_installed) else f"{pkg.name}   ✓"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, pkg.name)
            item.setToolTip(pkg.summary or pkg.name)
            self.results.addItem(item)
        self.result_count.setText(f"{len(matches)} package(s)")
        self.status.setText("Ready.")
        if self.results.count():
            self.results.setCurrentRow(0)

    def show_apt_details(self, item, _prev=None):
        if not item:
            return
        name = item.data(Qt.ItemDataRole.UserRole)
        pkg = self.apt.package(name)
        if not pkg:
            return
        self.current = pkg
        installed = pkg.installed or pkg.is_installed
        self.install_btn.setEnabled(not installed)
        self.remove_btn.setEnabled(installed)
        lic = pkg.license_hint or "See /usr/share/doc/" + pkg.name + "/copyright after installation"
        desc = html.escape(pkg.description or pkg.summary)
        src = html.escape(pkg.origin or "Debian")
        kind = _source_kind(pkg)
        badge = {"aureon": "Aureon official", "debian": "Debian",
                 "nonfree": "Proprietary / non-free", "thirdparty": "Third-party"}[kind]
        home = (f'<p><b>Homepage:</b> <a href="{html.escape(pkg.homepage)}">{html.escape(pkg.homepage)}</a></p>'
                if pkg.homepage else "")
        self.details.setHtml(f"""
        <h2 style="color:#E6EDF3">{html.escape(pkg.name)}</h2>
        <p style="color:#38E1FF"><b>{html.escape(badge)}</b></p>
        <p style="color:#8FA3B8">{html.escape(pkg.summary)}</p>
        <table cellspacing="6">
          <tr><td style="color:#8FA3B8">Version</td><td>{html.escape(pkg.version)}</td></tr>
          <tr><td style="color:#8FA3B8">Installed</td><td>{html.escape(pkg.installed_version or 'not installed')}</td></tr>
          <tr><td style="color:#8FA3B8">Section</td><td>{html.escape(pkg.section)}</td></tr>
          <tr><td style="color:#8FA3B8">Architecture</td><td>{html.escape(pkg.architecture)}</td></tr>
          <tr><td style="color:#8FA3B8">Package size</td><td>{util.human_bytes(pkg.size)}</td></tr>
          <tr><td style="color:#8FA3B8">Installed size</td><td>{util.human_bytes(pkg.installed_size)}</td></tr>
          <tr><td style="color:#8FA3B8">Source</td><td>{src}</td></tr>
          <tr><td style="color:#8FA3B8">License</td><td>{html.escape(lic)}</td></tr>
        </table>
        <pre style="white-space:pre-wrap; color:#C9D6E2; font-family:'Noto Sans Mono'">{desc}</pre>
        {home}
        """)

    def install_selected(self):
        if not self.current:
            return
        pkg = self.current

        def action():
            return self.apt.install([pkg.name])

        def finished(c, m):
            self.apt.reload()
            self.show_apt_details(self.results.currentItem())
        qt.show_output(self, f"Installing {pkg.name}", action, finished)

    def remove_selected(self):
        if not self.current:
            return
        pkg = self.current
        if not qt.confirm(self, "Remove package",
                          f"Remove {pkg.name}?\n\nDependent packages may also be removed. "
                          "Your personal files are not touched."):
            return

        def action():
            return self.apt.remove([pkg.name])

        def finished(c, m):
            self.apt.reload()
            self.show_apt_details(self.results.currentItem())
        qt.show_output(self, f"Removing {pkg.name}", action, finished)

    def refresh_lists(self):
        def finished(c, m):
            self.apt.reload()
            self.run_search()
        qt.show_output(self, "Refreshing package lists", self.apt.update, finished)

    # -------------------------------------------------------- Flatpak tab
    def build_flatpak_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        info = QFrame()
        info.setObjectName("Card")
        il = QHBoxLayout(info)
        il.setContentsMargins(16, 12, 16, 12)
        self.flat_state = qt.label("", "Muted")
        il.addWidget(self.flat_state, 1)
        self.flat_enable = qt.button("Enable Flathub", primary=True)
        self.flat_enable.clicked.connect(self.enable_flathub)
        il.addWidget(self.flat_enable)
        lay.addWidget(info)

        row = QHBoxLayout()
        self.flat_search = QLineEdit()
        self.flat_search.setPlaceholderText("Search Flathub applications…")
        self.flat_search.returnPressed.connect(self.search_flatpak)
        row.addWidget(self.flat_search, 1)
        b = qt.button("Search", primary=True)
        b.clicked.connect(self.search_flatpak)
        row.addWidget(b)
        refresh = qt.button("Refresh installed")
        refresh.clicked.connect(self.load_flatpak_installed)
        row.addWidget(refresh)
        lay.addLayout(row)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.flat_list = QListWidget()
        self.flat_list.currentItemChanged.connect(self.show_flat_details)
        split.addWidget(self.flat_list)
        self.flat_details = QTextBrowser()
        self.flat_details.setOpenExternalLinks(True)
        split.addWidget(self.flat_details)
        split.setSizes([520, 560])
        lay.addWidget(split, 1)
        fb = QHBoxLayout()
        self.flat_install = qt.button("Install", primary=True)
        self.flat_install.clicked.connect(self.install_flatpak)
        self.flat_install.setEnabled(False)
        fb.addWidget(self.flat_install)
        removable = qt.button("Uninstall", danger=True)
        removable.clicked.connect(self.remove_flatpak)
        fb.addWidget(removable)
        fb.addStretch(1)
        lay.addLayout(fb)

        self.update_flat_state()
        self.load_flatpak_installed()
        return page

    def update_flat_state(self):
        if not flatpak.available():
            self.flat_state.setText("Flatpak is not installed on this system.")
            self.flat_enable.setEnabled(False)
        elif flatpak.has_remote():
            self.flat_state.setText("Flathub is enabled. Applications are sandboxed by Flatpak.")
            self.flat_enable.setEnabled(False)
            self.flat_enable.setText("Enabled")
        else:
            self.flat_state.setText("Flathub is not enabled. Enable it to browse applications.")
            self.flat_enable.setEnabled(True)

    def enable_flathub(self):
        if not qt.confirm(self, "Enable Flathub?",
                          "Flathub is a community-run repository. Applications are sandboxed, "
                          "but are not reviewed by Canyon Lake Labs or Debian.\n\nEnable it?"):
            return
        qt.show_output(self, "Enabling Flathub", flatpak.add_flathub,
                       lambda c, m: (self.update_flat_state(), self.load_flatpak_installed()))

    def load_flatpak_installed(self):
        self.flat_list.clear()
        for app in flatpak.installed():
            item = QListWidgetItem(f"{app['name']}  ·  {app['id']}")
            item.setData(Qt.ItemDataRole.UserRole, ("installed", app))
            self.flat_list.addItem(item)
        if self.flat_list.count() == 0:
            it = QListWidgetItem("No Flatpak applications installed.")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.flat_list.addItem(it)

    def search_flatpak(self):
        query = self.flat_search.text().strip()
        if not query:
            self.load_flatpak_installed()
            return
        self.flat_list.clear()
        self.flat_state.setText(f"Searching Flathub for “{query}”…")

        def probe():
            rows = flatpak.search(query)
            return 0, json.dumps(rows)

        def done(code, payload):
            try:
                rows = json.loads(payload)
            except ValueError:
                rows = []
            for row in rows:
                item = QListWidgetItem(f"{row['name']}  ·  {row['id']}")
                item.setData(Qt.ItemDataRole.UserRole, ("remote", row))
                item.setToolTip(row.get("description", ""))
                self.flat_list.addItem(item)
            self.flat_state.setText(f"{len(rows)} result(s) from Flathub."
                                    if rows else "No results. Is Flathub enabled?")
        qt.run_async(probe, done)

    def show_flat_details(self, item, _prev=None):
        if not item or not item.data(Qt.ItemDataRole.UserRole):
            return
        kind, app = item.data(Qt.ItemDataRole.UserRole)
        self.flat_current = (kind, app)
        self.flat_install.setEnabled(kind != "installed")
        desc = html.escape(app.get("description") or app.get("name", ""))
        self.flat_details.setHtml(f"""
        <h2 style="color:#E6EDF3">{html.escape(app.get('name',''))}</h2>
        <p style="color:#8FA3B8">{html.escape(app.get('id',''))}</p>
        <p>{desc}</p>
        <p><b>Version:</b> {html.escape(app.get('version','unknown'))}<br>
        <b>Origin:</b> {html.escape(app.get('origin','Flathub'))}<br>
        <b>Status:</b> {'installed' if kind == 'installed' else 'available'}</p>
        <p style="color:#8FA3B8">Flatpak applications run in a sandbox. Permissions can be
        reviewed with Flatseal or <code>flatpak info --show-permissions</code>.</p>
        """)

    def install_flatpak(self):
        if not self.flat_current:
            return
        kind, app = self.flat_current
        if kind == "installed":
            return
        app_id = app["id"]

        def action():
            return flatpak.install(app_id)

        qt.show_output(self, f"Installing {app['name']}", action,
                       lambda c, m: self.load_flatpak_installed())

    def remove_flatpak(self):
        if not self.flat_current or self.flat_current[0] != "installed":
            return
        app = self.flat_current[1]
        if not qt.confirm(self, "Uninstall Flatpak", f"Uninstall {app['name']}?"):
            return
        qt.show_output(self, f"Uninstalling {app['name']}",
                       lambda: flatpak.remove(app["id"]),
                       lambda c, m: self.load_flatpak_installed())


def main() -> int:
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Aureon Software Center")
    app.setDesktopFileName("com.canyonlakelabs.aureon.software")
    qt.apply_style(app)
    win = SoftwareCenter()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
