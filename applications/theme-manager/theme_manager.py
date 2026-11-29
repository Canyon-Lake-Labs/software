#!/usr/bin/python3
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Aureon Theme Manager — apply, restore, import and export Delfino desktop themes."""
from __future__ import annotations

import argparse
import html
import sys
from pathlib import Path

sys.path.insert(0, "/usr/lib/python3/dist-packages")

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QFrame, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QScrollArea, QSpinBox,
                               QVBoxLayout, QWidget)

from aureonlib import qt, sessions, themes

GROUP_TITLES = {"windows": "Windows-inspired", "ubuntu": "Ubuntu-inspired", "native": "Native"}
DEFAULT_CHOICE = "Theme default"
BROWSE_CHOICE = "Browse…"
BADGE_COLOURS = {"live-tested": "#2e9d57", "partial": "#c98a00", "untested": "#7a7f87"}


class _Log(QObject):
    line = Signal(str)


class SessionsDialog(QDialog):
    """Install optional Xfce 4 / Ubuntu-style GNOME sessions.

    Installing a session never changes the running session. SDDM presents the
    new entry after logout, while Plasma remains the system default.
    """

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Desktop sessions")
        self.resize(720, 560)
        outer = QVBoxLayout(self)
        outer.addWidget(qt.header(
            "Desktop sessions",
            "KDE Plasma is the default. Install Xfce 4 or Ubuntu-style GNOME for the next login."))
        note = qt.label(
            "These are real desktop sessions from Debian packages, not Plasma skins. "
            "Installing one does not switch the current session. Log out, then choose "
            "the session in the SDDM login screen. Removing Plasma is never allowed here.",
            "Muted")
        note.setWordWrap(True)
        outer.addWidget(note)
        self.body = QVBoxLayout()
        outer.addLayout(self.body, 1)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.rejected.connect(self.reject)
        box.accepted.connect(self.accept)
        outer.addWidget(box)
        self.reload()

    def reload(self):
        while self.body.count():
            item = self.body.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for spec in sessions.status():
            card = qt.card()
            row = QHBoxLayout(card)
            row.setContentsMargins(18, 14, 18, 14)
            col = QVBoxLayout()
            col.addWidget(qt.label(spec["name"], "Section"))
            desc = qt.label(spec["description"], "Muted")
            desc.setWordWrap(True)
            col.addWidget(desc)
            if spec["installed"]:
                state = qt.label("Installed · choose it at the SDDM login screen", "Accent")
            elif spec["available"]:
                state = qt.label("Available · downloads from Debian", "Muted")
            else:
                state = qt.label("Unavailable · connect to the network and refresh APT", "Muted")
            col.addWidget(state)
            row.addLayout(col, 1)
            if spec["available"] and not spec["installed"]:
                btn = qt.button(f"Install {spec['name']}", primary=True)
                btn.clicked.connect(lambda _=False, key=spec["key"], name=spec["name"]:
                                    self.install(key, name))
                row.addWidget(btn)
            self.body.addWidget(card)
        self.body.addStretch(1)

    def install(self, key: str, name: str):
        if not qt.confirm(
                self, f"Install {name}",
                f"Install the {name} desktop session?\n\n"
                "This downloads Debian packages, adds the session to SDDM, and leaves "
                "KDE Plasma installed and selected as the default. The running desktop "
                "will not change. Log out after installation to choose the new session.\n\n"
                "Continue?"):
            return

        def action():
            return sessions.install(key)

        qt.show_output(self, f"Installing {name}", action, lambda c, m: self.reload())


class ThemeManager(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Aureon Theme Manager")
        self.resize(1120, 760)
        self.current = None
        self.custom_wallpaper = ""
        self.busy = False
        self.log = _Log()
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(qt.header(
            "Theme Manager",
            "KDE is the default. Eight complete Plasma experiences plus optional Xfce 4 and Ubuntu-style GNOME sessions."))
        body = QWidget()
        outer.addWidget(body, 1)
        row = QHBoxLayout(body)
        row.setContentsMargins(22, 18, 22, 18)
        row.setSpacing(18)

        self.list = QListWidget()
        self.list.setFixedWidth(270)
        self.list.currentItemChanged.connect(self._selected)
        row.addWidget(self.list)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        side_widget = QWidget()
        side = QVBoxLayout(side_widget)
        side.setContentsMargins(0, 0, 8, 0)
        side.setSpacing(8)
        scroll.setWidget(side_widget)
        row.addWidget(scroll, 1)
        self.preview = QLabel()
        self.preview.setFixedSize(600, 338)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setObjectName("preview")
        side.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignLeft)
        self.title = qt.label("", "Title")
        side.addWidget(self.title)
        self.desc = qt.label("", "Muted")
        self.desc.setWordWrap(True)
        side.addWidget(self.desc)
        self.meta = qt.label("")
        self.meta.setWordWrap(True)
        side.addWidget(self.meta)
        self.badge = qt.label("")
        self.badge.setTextFormat(Qt.TextFormat.RichText)
        self.badge.setWordWrap(True)
        side.addWidget(self.badge)
        self.deps = qt.label("")
        self.deps.setWordWrap(True)
        side.addWidget(self.deps)

        form = QFormLayout()
        self.variant = QComboBox()
        self.variant.currentIndexChanged.connect(self._variant_changed)
        form.addRow("Variant / taskbar alignment", self.variant)
        self.wallpaper = QComboBox()
        self.wallpaper.activated.connect(self._wallpaper_chosen)
        form.addRow("Wallpaper", self.wallpaper)
        self.icons = QComboBox()
        form.addRow("Icon theme", self.icons)
        self.cursor = QComboBox()
        form.addRow("Cursor theme", self.cursor)
        self.cursor_size = QSpinBox()
        self.cursor_size.setRange(16, 64)
        self.cursor_size.setSingleStep(4)
        form.addRow("Cursor size", self.cursor_size)
        self.sound = QComboBox()
        form.addRow("Sound theme", self.sound)
        side.addLayout(form)

        buttons = QHBoxLayout()
        self.apply_btn = qt.button("Apply", primary=True)
        self.apply_btn.clicked.connect(self.apply)
        self.restore_btn = qt.button("Restore previous")
        self.restore_btn.clicked.connect(self.restore_previous)
        self.reset_btn = qt.button("Reset to default")
        self.reset_btn.clicked.connect(self.reset)
        self.import_btn = qt.button("Import…")
        self.import_btn.clicked.connect(self.import_theme)
        self.export_btn = qt.button("Export…")
        self.export_btn.clicked.connect(self.export_theme)
        self.sessions_btn = qt.button("Desktop sessions…")
        self.sessions_btn.clicked.connect(lambda: SessionsDialog(self).exec())
        self.remove_btn = qt.button("Remove", danger=True)
        self.remove_btn.clicked.connect(self.remove_theme)
        for b in (self.apply_btn, self.restore_btn, self.reset_btn, self.import_btn,
                  self.export_btn, self.sessions_btn, self.remove_btn):
            buttons.addWidget(b)
        buttons.addStretch(1)
        side.addLayout(buttons)
        self.status = qt.label("", "Muted")
        self.status.setWordWrap(True)
        side.addWidget(self.status)
        side.addStretch(1)
        self.reload()

    # ---- list ------------------------------------------------------------
    def reload(self, select: str = ""):
        self.list.blockSignals(True)
        self.list.clear()
        selected = themes.current_selection().get("theme")
        try:
            target = select or selected or themes.default_theme().id
        except themes.ThemeError:
            target = select or selected or ""
        first = None
        for family, items in themes.grouped().items():
            if not items:
                continue
            head = QListWidgetItem(GROUP_TITLES[family].upper())
            head.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(head)
            for t in items:
                item = QListWidgetItem(f"  {t.name}" + ("  ● active" if t.id == selected else ""))
                item.setData(Qt.ItemDataRole.UserRole, t.id)
                self.list.addItem(item)
                if first is None or t.id == target:
                    first = item
        self.list.blockSignals(False)
        if first is not None:
            self.list.setCurrentItem(first)
        else:
            self.status.setText("No themes are installed. Install the aureon-themes package.")
        self.restore_btn.setEnabled(bool(themes.list_snapshots()))
        self._refresh_choices()

    def _refresh_choices(self):
        def fill(combo, names):
            combo.clear()
            combo.addItem(DEFAULT_CHOICE)
            combo.addItems(names)
        fill(self.icons, themes.installed_icon_themes())
        fill(self.cursor, themes.installed_cursor_themes())
        fill(self.sound, themes.installed_sound_themes())
        self.wallpaper.clear()
        self.wallpaper.addItem(DEFAULT_CHOICE, "")
        for w in themes.installed_wallpapers():
            self.wallpaper.addItem(w["name"], w["path"])
        self.wallpaper.addItem(BROWSE_CHOICE, "browse")
        self.cursor_size.setValue(24)

    def _selected(self, item, _prev=None):
        tid = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not tid:
            return
        try:
            self.current = themes.get(tid)
        except themes.ThemeError as exc:
            self.status.setText(str(exc))
            return
        t = self.current
        self.variant.blockSignals(True)
        self.variant.clear()
        for vid, v in t.variants.items():
            self.variant.addItem(v["name"], vid)
        saved = themes.current_selection()
        want = saved.get("variant") if saved.get("theme") == t.id else t.data["default_variant"]
        self.variant.setCurrentIndex(max(0, self.variant.findData(want)))
        self.variant.blockSignals(False)
        self.title.setText(t.name)
        self.desc.setText(t.data["description"])
        self.meta.setText(f"Resource level: {t.data['resource_level']}   ·   Start menu: "
                          f"{t.data['layout'].get('launcher', 'kickoff')}   ·   "
                          f"Panel: {t.data['layout'].get('position', 'bottom')}   ·   "
                          f"Source: {t.source}")
        self.remove_btn.setVisible(t.source == "user")
        self.export_btn.setEnabled(True)
        self._show_verification()
        self._show_deps()
        self._variant_changed()

    def _show_verification(self):
        ver = themes.verification(self.current)
        colour = BADGE_COLOURS[ver["state"]]
        lines = [f"<b style='color:{colour}'>{ver['label']}</b>"]
        if ver["state"] == "untested":
            lines.append("No live-test record: assets exist, but this theme has not been "
                         "verified on a running desktop.")
        if ver["date"]:
            lines.append(f"Tested on: {html.escape(ver['date'])}")
        if ver["environment"]:
            lines.append(f"Environment: {html.escape(ver['environment'])}")
        if ver["variants"]:
            lines.append("Variants tested: " + html.escape(", ".join(ver["variants"])))
        if ver["notes"]:
            lines.append(f"Notes: {html.escape(ver['notes'])}")
        self.badge.setText("<br>".join(lines))

    def _show_deps(self):
        dep = themes.dependencies(self.current)
        colour = {"ready": "#2e9d57", "degraded": "#c98a00", "missing": "#c0392b"}[dep["state"]]
        lines = [f"<b style='color:{colour}'>Dependencies: {dep['state']}</b>"]
        if dep["missing_tools"]:
            lines.append("Missing tools: " + ", ".join(dep["missing_tools"]))
        if dep["missing_plasmoids"]:
            lines.append("Missing widgets: " + ", ".join(dep["missing_plasmoids"]))
        lines += dep["notes"]
        if dep["optional_missing"]:
            lines.append("Optional, not found: " + ", ".join(dep["optional_missing"]))
        lines.append(f"Session: {themes.session_type()}")
        self.deps.setTextFormat(Qt.TextFormat.RichText)
        self.deps.setText("<br>".join(lines))
        self.apply_btn.setEnabled(dep["ok"] and not self.busy)
        self.apply_btn.setToolTip("" if dep["ok"] else "Required components are missing.")

    def _variant_changed(self, *_):
        if not self.current:
            return
        vid = self.variant.currentData()
        path = self.current.preview(vid)
        pix = QPixmap(str(path))
        if pix.isNull():
            self.preview.setText("Preview unavailable")
        else:
            self.preview.setPixmap(pix.scaled(self.preview.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                              Qt.TransformationMode.SmoothTransformation))

    def _wallpaper_chosen(self, index):
        if self.wallpaper.itemData(index) == "browse":
            path, _ = QFileDialog.getOpenFileName(self, "Choose wallpaper", str(Path.home()),
                                                  "Images (*.png *.jpg *.jpeg *.webp)")
            if path:
                self.wallpaper.insertItem(index, Path(path).stem, path)
                self.wallpaper.setCurrentIndex(index)
            else:
                self.wallpaper.setCurrentIndex(0)

    def overrides(self) -> dict:
        out = {}
        for key, combo in (("icons", self.icons), ("cursor", self.cursor), ("sound", self.sound)):
            if combo.currentIndex() > 0:
                out[key] = combo.currentText()
        wall = self.wallpaper.currentData()
        if wall and wall != "browse":
            out["wallpaper"] = wall
        if self.cursor_size.value() != 24 or "cursor" in out:
            out["cursor_size"] = self.cursor_size.value()
        return out

    # ---- actions ---------------------------------------------------------
    def _run(self, title: str, fn, done=None):
        """Run fn() -> themes.Result off the GUI thread, streaming real output."""
        if self.busy:
            return None
        self.busy = True
        for b in (self.apply_btn, self.restore_btn, self.reset_btn, self.import_btn):
            b.setEnabled(False)
        dlg = qt.OutputDialog(self, title)
        dlg.close_btn.setEnabled(False)
        self.log.line.connect(dlg.append)

        def work():
            res = fn(self.log.line.emit)
            return (0 if res.ok else 1), res.text()

        def finished(code, text):
            try:
                self.log.line.disconnect(dlg.append)
            except (RuntimeError, TypeError):
                pass
            dlg.done_with(code, "")
            dlg.view.setPlainText(text)
            self.busy = False
            self.status.setText(text.splitlines()[-1] if text else "")
            self.reload(self.current.id if self.current else "")
            if self.current:
                self._show_deps()
            if done:
                done(code)

        qt.run_async(work, finished)
        dlg.exec()
        return dlg

    def apply(self):
        if not self.current:
            return
        tid, vid, over = self.current.id, self.variant.currentData(), self.overrides()
        if not qt.confirm(self, "Apply theme",
                          f"Apply {self.current.name}?\nThe panel layout will be replaced. "
                          "Your current state is saved so you can restore it."):
            return
        self._run(f"Applying {self.current.name}", lambda log: themes.apply(tid, vid, over, log))

    def restore_previous(self):
        if not qt.confirm(self, "Restore previous", "Restore the desktop state saved before the last change?"):
            return
        self._run("Restoring previous state", lambda log: themes.restore_previous(log))

    def reset(self):
        if not qt.confirm(self, "Reset", "Reset to the Aureon default theme and clear customisations?"):
            return
        self._run("Resetting to default", lambda log: themes.reset_defaults(log))

    def import_theme(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import theme", str(Path.home()), "Theme archives (*.zip)")
        if not path:
            return
        try:
            theme = themes.import_theme(path)
        except themes.ThemeError as exc:
            qt.error(self, "Import failed", str(exc))
            return
        self.status.setText(f"Imported {theme.name}.")
        self.reload(theme.id)

    def export_theme(self):
        if not self.current:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export theme",
                                              str(Path.home() / f"{self.current.id}.zip"), "Theme archives (*.zip)")
        if not path:
            return
        try:
            out = themes.export_theme(self.current.id, path)
        except (themes.ThemeError, OSError) as exc:
            qt.error(self, "Export failed", str(exc))
            return
        self.status.setText(f"Exported to {out}.")

    def remove_theme(self):
        if not self.current or not qt.confirm(self, "Remove theme", f"Remove {self.current.name}?"):
            return
        try:
            themes.remove_user_theme(self.current.id)
        except (themes.ThemeError, OSError) as exc:
            qt.error(self, "Remove failed", str(exc))
            return
        self.reload()


def cli(argv: list[str]) -> int:
    """Small non-GUI entry point used by first login and recovery."""
    parser = argparse.ArgumentParser(prog="aureon-theme-manager")
    parser.add_argument("--list", action="store_true", help="list available themes")
    parser.add_argument("--apply", metavar="THEME", help="apply a theme")
    parser.add_argument("--variant", help="variant id for --apply")
    parser.add_argument("--reset", action="store_true", help="reset to the default theme")
    parser.add_argument("--restore", action="store_true", help="restore the previous desktop state")
    parser.add_argument("--json", action="store_true", help="machine-readable output where supported")
    args = parser.parse_args(argv)
    if args.list:
        data = [{"id": t.id, "name": t.name, "family": t.data["family"],
                 "default": bool(t.data.get("default")), "source": t.source}
                for t in themes.discover()]
        if args.json:
            import json
            print(json.dumps(data, indent=2))
        else:
            for item in data:
                print(f"{item['id']:14} {item['name']:20} {item['family']}")
        return 0
    if args.apply or args.reset:
        result = themes.reset_defaults() if args.reset else themes.apply(args.apply, args.variant)
        print(result.text())
        return 0 if result.ok else 1
    if args.restore:
        result = themes.restore_previous()
        print(result.text())
        return 0 if result.ok else 1
    return -1


def main() -> int:
    if len(sys.argv) > 1:
        code = cli(sys.argv[1:])
        if code >= 0:
            return code
    app = QApplication(sys.argv)
    app.setApplicationName("Aureon Theme Manager")
    qt.apply_style(app)
    app.setWindowIcon(qt.app_icon())
    win = ThemeManager()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
