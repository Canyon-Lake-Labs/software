#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Aureon Driver Fetcher: inspect the machine and install matching firmware."""
from __future__ import annotations

import sys

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QMainWindow,
                               QPlainTextEdit, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget, QHeaderView)

from aureonlib import driverfetch, qt, util


class Job(QObject):
    """Runs a callable on a worker thread, relaying real output lines."""
    line = Signal(str)
    done = Signal(int, str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            code, text = self.fn(self.line.emit)
        except Exception as exc:  # surfaced to the user, never swallowed
            code, text = 1, str(exc)
        self.done.emit(int(code), text)


class ProgressDialog(qt.OutputDialog):
    def __init__(self, parent, title):
        super().__init__(parent, title)
        self.close_btn.setEnabled(False)


class DriverFetcher(QMainWindow):
    COLS = ["Install", "Package", "Type", "Status", "Why"]
    scanned = Signal(object)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Aureon Driver Fetcher")
        self.resize(1000, 760)
        self.plan: driverfetch.Plan | None = None
        self._threads: list[tuple[QThread, Job]] = []
        self.scanned.connect(self._show_plan)

        root = QWidget()
        self.setCentralWidget(root)
        col = QVBoxLayout(root)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        bar = QWidget()
        bar_row = QHBoxLayout(bar)
        self.refresh_btn = qt.button("Refresh")
        self.refresh_btn.setToolTip("Re-scan hardware and package state")
        self.refresh_btn.clicked.connect(self.refresh)
        self.lists_btn = qt.button("Update package lists")
        self.lists_btn.setToolTip("Runs apt-get update through aureon-helper")
        self.lists_btn.clicked.connect(self.update_lists)
        bar_row.addWidget(self.lists_btn)
        bar_row.addWidget(self.refresh_btn)
        col.addWidget(qt.header("Aureon Driver Fetcher",
                                "Detects your hardware and picks safe firmware and open drivers", bar))

        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(24, 16, 24, 16)
        lay.addWidget(qt.label("Detected hardware", "Accent"))
        self.hw_view = self._text(150)
        lay.addWidget(self.hw_view)
        lay.addWidget(qt.label("Firmware gaps", "Accent"))
        self.gap_view = self._text(90)
        lay.addWidget(self.gap_view)
        lay.addWidget(qt.label("Recommended packages", "Accent"))
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(len(self.COLS) - 1, QHeaderView.ResizeMode.Stretch)
        self.table.itemChanged.connect(lambda _i: self._update_install_state())
        lay.addWidget(self.table, 1)
        self.status = qt.label("Scanning…", "Subtitle")
        lay.addWidget(self.status)
        row = QHBoxLayout()
        self.details_btn = qt.button("Plan details")
        self.details_btn.clicked.connect(self.show_details)
        self.install_btn = qt.button("Install selected", primary=True)
        self.install_btn.clicked.connect(self.install)
        row.addWidget(self.details_btn)
        row.addStretch(1)
        row.addWidget(self.install_btn)
        lay.addLayout(row)
        col.addWidget(body, 1)
        self.details_btn.setEnabled(False)
        self.install_btn.setEnabled(False)
        self.refresh()

    @staticmethod
    def _text(height: int) -> QPlainTextEdit:
        w = QPlainTextEdit()
        w.setReadOnly(True)
        w.setFixedHeight(height)
        w.setFont(QFont("Noto Sans Mono", 9))
        return w

    # ---- background work
    def _spawn(self, fn, on_line=None, on_done=None):
        thread = QThread(self)
        job = Job(fn)
        job.moveToThread(thread)
        if on_line:
            job.line.connect(on_line)
        job.done.connect(lambda c, t: (on_done and on_done(c, t), thread.quit()))
        thread.started.connect(job.run)
        thread.finished.connect(lambda: self._threads.remove((thread, job)))
        self._threads.append((thread, job))
        thread.start()

    def closeEvent(self, event):
        for thread, _job in list(self._threads):
            thread.quit()
            thread.wait(3000)
        super().closeEvent(event)

    # ---- scanning
    def refresh(self):
        self.refresh_btn.setEnabled(False)
        self.install_btn.setEnabled(False)
        self.status.setText("Scanning hardware and package state…")

        def work(_emit):
            self.scanned.emit(driverfetch.plan())
            return 0, ""
        self._spawn(work, on_done=lambda c, t: self._scan_done(c, t))

    def _scan_done(self, code, text):
        self.refresh_btn.setEnabled(True)
        if code:
            self.status.setText(f"Scan failed: {text}")

    def _show_plan(self, plan):
        self.plan = plan
        hw = plan.hardware
        lines = []
        lines.append(f"CPU: {hw.cpu_model or 'not exposed'}"
                     + (" (virtual machine)" if hw.is_vm else ""))
        for label, devs, none in (("PCI", [f"{d.description} [{d.vendor}:{d.device}]"
                                           + (f" driver={d.driver}" if d.driver else "")
                                           for d in hw.pci if d.class_id[:2] in ("02", "03", "04")],
                                   "none exposed"),
                                  ("USB", [f"{u.description} [{u.vendor}:{u.product}]" for u in hw.usb
                                           if driverfetch.KEYWORDS_NET.search(u.description)],
                                   "no network/Bluetooth USB devices exposed")):
            pr = hw.probes.get(label.lower())
            if pr and pr.status == "unavailable":
                lines.append(f"{label}: not exposed — {pr.detail}")
            elif devs:
                lines += [f"{label}: {d}" for d in devs]
            else:
                lines.append(f"{label}: {none}")
        nets = [f"{n.name} ({'wireless' if n.wireless else 'wired'}, {n.driver or 'no driver'}, {n.state or '?'})"
                for n in hw.net if n.name != "lo"]
        lines.append("Network interfaces: " + (", ".join(nets) if nets else "none exposed"))
        rk = hw.probes.get("rfkill")
        if rk and rk.status == "unavailable":
            lines.append(f"rfkill: not exposed — {rk.detail}")
        else:
            lines.append("rfkill: " + ("; ".join(hw.rfkill) if hw.rfkill else "no radio switches exposed"))
        self.hw_view.setPlainText("\n".join(lines))

        gp = []
        dm = hw.probes.get("dmesg")
        if dm and dm.status == "unavailable":
            gp.append(f"Kernel log not exposed to this user, so missing-firmware lines cannot be read: {dm.detail}")
        gp += [f"{g.summary}: {g.detail}" for g in plan.gaps]
        if not plan.gaps and not (dm and dm.status == "unavailable"):
            gp.append("No firmware gaps reported by the kernel log.")
        self.gap_view.setPlainText("\n".join(gp))

        self.table.blockSignals(True)
        self.table.setRowCount(len(plan.items))
        for r, it in enumerate(plan.items):
            chk = QTableWidgetItem()
            if it.installable:
                chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                chk.setCheckState(Qt.CheckState.Checked if it.default_selected else Qt.CheckState.Unchecked)
            else:
                chk.setFlags(Qt.ItemFlag.NoItemFlags)
                chk.setToolTip("Already installed" if it.installed else "Not available in the configured apt sources")
            why = "; ".join(it.reasons)
            if it.opt_in:
                why += "  ⚠ " + it.warning
            cells = [chk, QTableWidgetItem(it.package),
                     QTableWidgetItem("proprietary (opt-in)" if it.opt_in else it.category),
                     QTableWidgetItem(it.status), QTableWidgetItem(why)]
            for c, cell in enumerate(cells[1:], 1):
                cell.setToolTip(why)
            for c, cell in enumerate(cells):
                self.table.setItem(r, c, cell)
        self.table.blockSignals(False)
        self.details_btn.setEnabled(True)
        if not plan.items:
            self.status.setText("No hardware needing catalog drivers or firmware was exposed on this machine.")
        self._update_install_state()

    def selected(self) -> list[str]:
        out = []
        for r in range(self.table.rowCount()):
            chk = self.table.item(r, 0)
            if chk.checkState() == Qt.CheckState.Checked and chk.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                out.append(self.table.item(r, 1).text())
        return out

    def _update_install_state(self):
        if not self.plan:
            return
        n = len(self.selected())
        self.install_btn.setEnabled(n > 0)
        self.install_btn.setText(f"Install selected ({n})" if n else "Install selected")
        if self.plan.items:
            self.status.setText(f"{n} package(s) selected." if n else
                                "Nothing selected (installed or unavailable packages cannot be selected).")

    # ---- actions
    def show_details(self):
        if not self.plan:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Plan details")
        dlg.resize(820, 560)
        v = QVBoxLayout(dlg)
        view = QPlainTextEdit(self.plan.details() or "Empty plan.")
        view.setReadOnly(True)
        view.setFont(QFont("Noto Sans Mono", 9))
        v.addWidget(view)
        close = qt.button("Close")
        close.clicked.connect(dlg.accept)
        v.addWidget(close)
        dlg.exec()

    def _run_dialog(self, title, fn, after=None):
        dlg = ProgressDialog(self, title)

        def done(code, text):
            dlg.done_with(code, "" if text and dlg.view.toPlainText() else text)
            if after:
                after(code)
        self._spawn(lambda emit: fn(emit), on_line=dlg.append, on_done=done)
        dlg.exec()

    def update_lists(self):
        if not qt.confirm(self, "Update package lists",
                          "Run 'apt-get update' with administrator rights through aureon-helper?"):
            return
        self._run_dialog("Updating package lists", lambda emit: driverfetch.update_lists(emit),
                         after=lambda c: self.refresh())

    def install(self):
        if not self.plan:
            return
        pkgs = self.selected()
        if not pkgs:
            return
        opt = [p for p in pkgs if self.plan.item(p).opt_in]
        text = "Install these packages with administrator rights?\n\n" + "\n".join(f"  • {p}" for p in pkgs)
        if opt:
            text += "\n\nLICENSE WARNING:\n" + "\n".join(self.plan.item(p).warning for p in opt)
        if not qt.confirm(self, "Confirm installation", text):
            return
        plan = self.plan
        self._run_dialog("Installing drivers and firmware",
                         lambda emit: driverfetch.install(plan, pkgs, accept_licenses=bool(opt), on_line=emit),
                         after=lambda c: self.refresh())


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Aureon Driver Fetcher")
    qt.apply_style(app)
    window = DriverFetcher()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
