# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Qt helpers shared by the Aureon desktop applications."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal
from PySide6.QtGui import QFont, QIcon, QPixmap
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFrame,
                               QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from . import ACCENT, GOLD, MIST, SLATE, util

STYLESHEET = f"""
* {{
    font-family: "Noto Sans", "DejaVu Sans", sans-serif;
    font-size: 10pt;
}}
QWidget {{
    background-color: #0A0F1A;
    color: #E6EDF3;
}}
QLabel {{ background: transparent; }}
QMainWindow, QDialog {{ background-color: #0A0F1A; }}
QFrame#Card {{
    background-color: #101A28;
    border: 1px solid #1E2C3D;
    border-radius: 12px;
}}
QFrame#Header {{
    background-color: #0C1420;
    border-bottom: 1px solid #1E2C3D;
}}
QLabel#Title {{ font-size: 22pt; font-weight: 700; color: #E6EDF3; }}
QLabel#Subtitle {{ font-size: 10pt; color: #8FA3B8; }}
QLabel#Section {{ font-size: 12pt; font-weight: 600; color: #E6EDF3; }}
QLabel#Muted {{ color: #8FA3B8; }}
QLabel#Accent {{ color: {ACCENT}; }}
QLabel#Gold {{ color: {GOLD}; }}
QLabel#Big {{ font-size: 18pt; font-weight: 600; }}
QPushButton {{
    background-color: #172435;
    color: #E6EDF3;
    border: 1px solid #26384C;
    border-radius: 8px;
    padding: 7px 14px;
}}
QPushButton:hover {{ background-color: #1E3047; border-color: {ACCENT}; }}
QPushButton:pressed {{ background-color: #12202F; }}
QPushButton:disabled {{ color: #5F7288; border-color: #1B2838; }}
QPushButton#Primary {{
    background-color: {ACCENT};
    color: #061014;
    border: none;
    font-weight: 600;
}}
QPushButton#Primary:hover {{ background-color: #3FE0D6; }}
QPushButton#Danger {{ background-color: #3A1A22; border-color: #7A3040; color: #FFB3B3; }}
QPushButton#Primary:disabled {{ background-color: #163A3A; color: #5F7288; }}
QPushButton#Danger:disabled {{ background-color: #231A1E; border-color: #35242A; color: #6F5A60; }}
QLineEdit, QComboBox, QSpinBox {{
    background-color: #0E1826;
    border: 1px solid #253548;
    border-radius: 8px;
    padding: 7px 10px;
    selection-background-color: {ACCENT};
    selection-color: #061014;
}}
QLineEdit:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{
    background-color: #0E1826;
    border: 1px solid #253548;
    selection-background-color: #17424A;
}}
QListWidget, QTreeWidget, QTableWidget, QTextBrowser, QPlainTextEdit {{
    background-color: #0C1522;
    border: 1px solid #1C2A3A;
    border-radius: 8px;
    alternate-background-color: #0F1A28;
    selection-background-color: #17424A;
    selection-color: #E6EDF3;
}}
QListWidget::item {{ padding: 7px 8px; border-radius: 5px; }}
QListWidget::item:selected {{ background-color: #17424A; }}
QHeaderView::section {{
    background-color: #111D2C;
    color: #8FA3B8;
    border: none;
    padding: 6px;
}}
QTabWidget::pane {{ border: 1px solid #1C2A3A; border-radius: 8px; }}
QTabBar::tab {{
    background: #0E1826;
    color: #8FA3B8;
    padding: 8px 16px;
    border: 1px solid #1C2A3A;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
}}
QTabBar::tab:selected {{ background: #172435; color: #E6EDF3; }}
QProgressBar {{
    background-color: #0E1826;
    border: 1px solid #253548;
    border-radius: 5px;
    text-align: center;
    height: 14px;
}}
QProgressBar::chunk {{ background-color: {ACCENT}; border-radius: 4px; }}
QScrollBar:vertical {{ background: #0A0F1A; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #26384C; min-height: 24px; border-radius: 5px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QCheckBox {{ spacing: 8px; }}
QToolTip {{
    background-color: #101A28; color: #E6EDF3;
    border: 1px solid #2A4058; padding: 6px;
}}
"""


def app_icon() -> QIcon:
    for name in ("aureon-mark", "aureon"):
        icon = QIcon.fromTheme(name)
        if not icon.isNull():
            return icon
    path = Path("/usr/share/pixmaps/aureon-mark.png")
    return QIcon(str(path)) if path.exists() else QIcon()


def apply_style(app: QApplication):
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)
    app.setWindowIcon(app_icon())


def label(text: str, kind: str = "") -> QLabel:
    lab = QLabel(text)
    if kind:
        lab.setObjectName(kind)
    return lab


def button(text: str, primary: bool = False, danger: bool = False) -> QPushButton:
    b = QPushButton(text)
    if primary:
        b.setObjectName("Primary")
    if danger:
        b.setObjectName("Danger")
    return b


def card() -> QFrame:
    frame = QFrame()
    frame.setObjectName("Card")
    return frame


def hline() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    line.setStyleSheet("color: #1C2A3A;")
    return line


class Worker(QObject):
    finished = Signal(int, str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            result = self.fn()
            if isinstance(result, tuple) and len(result) == 2:
                code, msg = result
            else:
                code, msg = 0, str(result)
        except Exception as exc:
            code, msg = 1, str(exc)
        self.finished.emit(int(code), str(msg))


class Task(QRunnable):
    def __init__(self, fn, callback):
        super().__init__()
        self.worker = Worker(fn)
        self.worker.finished.connect(callback)
        self.setAutoDelete(True)

    def run(self):
        self.worker.run()


def run_async(fn, callback) -> None:
    QThreadPool.globalInstance().start(Task(fn, callback))


class OutputDialog(QDialog):
    """Shows real command output, with a live status line."""

    def __init__(self, parent, title: str, text: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(760, 520)
        layout = QVBoxLayout(self)
        self.status = label("Working…", "Accent")
        layout.addWidget(self.status)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setPlainText(text)
        self.view.setFont(QFont("Noto Sans Mono", 9))
        layout.addWidget(self.view, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.close_btn = button("Close")
        self.close_btn.clicked.connect(self.accept)
        row.addWidget(self.close_btn)
        layout.addLayout(row)

    def append(self, text: str):
        self.view.appendPlainText(text)
        self.view.verticalScrollBar().setValue(self.view.verticalScrollBar().maximum())

    def done_with(self, code: int, text: str):
        self.status.setText("Completed successfully." if code == 0 else f"Failed (exit {code}).")
        if text:
            self.append(text)
        self.close_btn.setEnabled(True)


def show_output(parent, title: str, fn, on_done=None):
    dlg = OutputDialog(parent, title)
    dlg.close_btn.setEnabled(False)

    def finished(code, text):
        dlg.done_with(code, text)
        if on_done:
            on_done(code, text)

    run_async(fn, finished)
    dlg.exec()
    return dlg


def confirm(parent, title: str, text: str) -> bool:
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(text)
    box.setIcon(QMessageBox.Icon.Question)
    box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    box.setDefaultButton(QMessageBox.StandardButton.No)
    return box.exec() == QMessageBox.StandardButton.Yes


def info(parent, title: str, text: str):
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(text)
    box.setIcon(QMessageBox.Icon.Information)
    box.exec()


def error(parent, title: str, text: str):
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(text)
    box.setIcon(QMessageBox.Icon.Critical)
    box.exec()


def header(title: str, subtitle: str, extra: QWidget | None = None) -> QWidget:
    from PySide6.QtCore import Qt
    frame = QFrame()
    frame.setObjectName("Header")
    row = QHBoxLayout(frame)
    row.setContentsMargins(24, 16, 24, 16)
    logo = QLabel()
    pix = app_icon().pixmap(44, 44)
    if not pix.isNull():
        logo.setPixmap(pix)
    row.addWidget(logo)
    col = QVBoxLayout()
    col.setSpacing(2)
    col.addWidget(label(title, "Title"))
    col.addWidget(label(subtitle, "Subtitle"))
    row.addLayout(col)
    row.addStretch(1)
    if extra:
        row.addWidget(extra)
    return frame


def busy_row() -> QWidget:
    from PySide6.QtWidgets import QProgressBar
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    bar = QProgressBar()
    bar.setRange(0, 0)
    bar.setFixedWidth(180)
    lay.addWidget(bar)
    return w


def open_path(path: str):
    util.open_url(f"file://{path}")


def debounce(widget, msec: int, fn):
    timer = QTimer(widget)
    timer.setSingleShot(True)
    timer.setInterval(msec)
    timer.timeout.connect(fn)
    return timer


from PySide6.QtCore import Qt  # noqa: E402  (used by confirm/info above)
