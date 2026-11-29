#!/usr/bin/python3
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Aureon Network Manager — NetworkManager diagnostics and Wi-Fi control."""
from __future__ import annotations

import sys

sys.path.insert(0, "/usr/lib/python3/dist-packages")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox,
                               QFormLayout, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QMainWindow, QPushButton, QTableWidget,
                               QTableWidgetItem, QTabWidget, QTextBrowser,
                               QVBoxLayout, QWidget)

from aureonlib import network, system, util
from aureonlib import qt


class WifiDialog(QDialog):
    def __init__(self, parent, ssid: str, secured: bool):
        super().__init__(parent)
        self.setWindowTitle("Connect to Wi-Fi")
        self.resize(460, 220)
        lay = QVBoxLayout(self)
        self.ssid = QLineEdit(ssid)
        self.ssid.setReadOnly(True)
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("Wi-Fi password" if secured else "No password required")
        self.show_pw = QCheckBox("Show password")
        self.show_pw.toggled.connect(
            lambda on: self.password.setEchoMode(
                QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))
        form = QFormLayout()
        form.addRow("Network", self.ssid)
        form.addRow("Password", self.password)
        lay.addLayout(form)
        lay.addWidget(self.show_pw)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                               QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)

    def accept(self):
        if "802.1" in self.parent().selected_security and not self.password.text():
            qt.error(self, "Password required", "This network uses enterprise authentication, "
                     "which must be configured with Network Settings.")
            return
        super().accept()


class NetworkManager(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Aureon Network Manager")
        self.resize(1120, 760)
        self.selected_security = ""
        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(qt.header("Network Manager",
                                "Wi-Fi, interfaces, DNS, and real connectivity tests"))
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)
        self.tabs.addTab(self.page_wifi(), "Wi-Fi")
        self.tabs.addTab(self.page_interfaces(), "Interfaces")
        self.tabs.addTab(self.page_diagnostics(), "Diagnostics")
        self.load_status()
        self.load_wifi()
        self.load_interfaces()

    def page_wifi(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 16, 20, 16)
        self.status_label = qt.label("…", "Big")
        lay.addWidget(self.status_label)
        row = QHBoxLayout()
        scan = qt.button("Scan for networks", primary=True)
        scan.clicked.connect(self.load_wifi)
        row.addWidget(scan)
        self.radio_btn = qt.button("Disable Wi-Fi")
        self.radio_btn.clicked.connect(self.toggle_wifi)
        row.addWidget(self.radio_btn)
        disc = qt.button("Disconnect")
        disc.clicked.connect(self.disconnect)
        row.addWidget(disc)
        row.addStretch(1)
        lay.addLayout(row)
        self.wifi_table = QTableWidget(0, 4)
        self.wifi_table.setHorizontalHeaderLabels(["SSID", "Signal", "Security", "Rate"])
        self.wifi_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.wifi_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.wifi_table.cellDoubleClicked.connect(self.connect_selected)
        lay.addWidget(self.wifi_table, 1)
        note = qt.label("Double-click a network to connect. Passwords are passed directly to "
                        "NetworkManager and are never stored by Aureon.", "Muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        return page

    def page_interfaces(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 16, 20, 16)
        self.iface_table = QTableWidget(0, 5)
        self.iface_table.setHorizontalHeaderLabels(["Interface", "State", "Connection", "IPv4", "MAC"])
        self.iface_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.iface_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        lay.addWidget(self.iface_table, 1)
        self.dns_view = QTextBrowser()
        self.dns_view.setMaximumHeight(180)
        lay.addWidget(self.dns_view)
        row = QHBoxLayout()
        b = qt.button("Refresh", primary=True)
        b.clicked.connect(self.load_interfaces)
        row.addWidget(b)
        restart = qt.button("Restart NetworkManager")
        restart.clicked.connect(self.restart_nm)
        row.addWidget(restart)
        row.addStretch(1)
        lay.addLayout(row)
        return page

    def page_diagnostics(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 16, 20, 16)
        self.diag = QTextBrowser()
        lay.addWidget(self.diag, 1)
        row = QHBoxLayout()
        ping = qt.button("Ping 1.1.1.1", primary=True)
        ping.clicked.connect(lambda: self.run_ping("1.1.1.1"))
        row.addWidget(ping)
        dns = qt.button("Ping DNS name")
        dns.clicked.connect(lambda: self.run_ping("canyonlakelabs.com"))
        row.addWidget(dns)
        repair = qt.button("Repair Wi-Fi")
        repair.clicked.connect(self.repair_wifi)
        row.addWidget(repair)
        row.addStretch(1)
        lay.addLayout(row)
        return page

    def repair_wifi(self):
        if not qt.confirm(self, "Repair Wi-Fi",
                          "Clear a soft rfkill block and ask NetworkManager to enable Wi-Fi?\n\n"
                          "This does not change passwords or security settings."):
            return

        def done(code, text):
            self.diag.setPlainText(text or "Wi-Fi repair finished.")
            self.load_status()
            self.load_interfaces()
            self.load_wifi()

        qt.show_output(self, "Repairing Wi-Fi", network.repair_wifi, done)

    def load_status(self):
        try:
            st = network.status()
            self.status_label.setText(f"Network state: {st['state'].replace('-', ' ')} · "
                                      f"connectivity: {st['connectivity']} · "
                                      f"Wi-Fi {'on' if st['wifi'] else 'off'}")
            self.radio_btn.setText("Disable Wi-Fi" if st["wifi"] else "Enable Wi-Fi")
        except Exception as exc:
            self.status_label.setText(f"NetworkManager unavailable: {exc}")

    def load_wifi(self):
        if not network.available():
            self.wifi_table.setRowCount(0)
            self.status_label.setText("NetworkManager is not available.")
            return
        try:
            st = network.status()
        except Exception as exc:
            self.status_label.setText(f"NetworkManager unavailable: {exc}")
            self.wifi_table.setRowCount(0)
            return
        if not st.get("wifi"):
            self.wifi_table.setRowCount(0)
            self.status_label.setText("Wi-Fi is off")
            self.diag.setPlainText(
                "Wi-Fi is disabled. Press Enable Wi-Fi, then Scan for networks. If the "
                "button does not turn it on, use Diagnostics → Repair Wi-Fi to clear a "
                "soft rfkill block.")
            return
        self.status_label.setText("Scanning for Wi-Fi networks…")
        QApplication.processEvents()

        def work():
            return 0, network.wifi_scan(True)

        def done(code, nets):
            self.load_status()
            self.wifi_table.setRowCount(len(nets))
            for i, n in enumerate(nets):
                vals = [n.ssid + ("  (connected)" if n.in_use else ""), f"{n.signal}%",
                        n.security, n.rate]
                for j, v in enumerate(vals):
                    self.wifi_table.setItem(i, j, QTableWidgetItem(str(v)))
            if nets:
                self.status_label.setText(
                    f"{len(nets)} Wi-Fi network{'s' if len(nets) != 1 else ''} found")
                self.diag.setPlainText(
                    "Double-click a network to connect. The list comes from NetworkManager's "
                    "real scan; hidden networks are not shown until you connect by name.")
            else:
                self.status_label.setText("No Wi-Fi networks found")
                self.diag.setPlainText(
                    "No networks were returned by NetworkManager. Check that Wi-Fi is "
                    "enabled, the adapter is not blocked by rfkill, and the access point "
                    "is in range. Use Diagnostics → Repair Wi-Fi for a soft block.")
        qt.run_async(work, done)

    def load_interfaces(self):
        self.iface_table.setRowCount(0)
        nets = system.network()
        self.iface_table.setRowCount(len(nets))
        for i, n in enumerate(nets):
            for j, v in enumerate((n.interface, n.state, n.connection or "—", n.ipv4 or "—", n.mac)):
                self.iface_table.setItem(i, j, QTableWidgetItem(str(v)))
        self.dns_view.setHtml(f"<p><b>DNS servers</b>: {', '.join(network.dns_servers()) or 'none'}</p>"
                              f"<p><b>Active connections</b>: "
                              f"{len([c for c in network.connections() if c.active])}</p>"
                              "<p>Interface addresses are read from psutil and NetworkManager. "
                              "No traffic is captured.</p>")

    def connect_selected(self, row: int, _col: int):
        ssid_item = self.wifi_table.item(row, 0)
        sec_item = self.wifi_table.item(row, 2)
        if not ssid_item:
            return
        ssid = ssid_item.text().replace("  (connected)", "").strip()
        sec = sec_item.text() if sec_item else ""
        self.selected_security = sec
        dlg = WifiDialog(self, ssid, sec not in ("", "Open", "--"))
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self.status_label.setText(f"Connecting to {ssid}…")
        QApplication.processEvents()
        pw = dlg.password.text()

        def done(code, text):
            if code == 0:
                self.status_label.setText(f"Connected to {ssid}.")
                qt.info(self, "Connected", f"NetworkManager connected to {ssid}.")
            else:
                self.status_label.setText("Connection failed.")
                qt.error(self, "Connection failed", text or "NetworkManager returned an error.")
            self.load_status()
            self.load_interfaces()

        qt.run_async(lambda: network.connect_wifi(ssid, pw), done)

    def toggle_wifi(self):
        try:
            enabled = network.status()["wifi"]
        except Exception:
            enabled = False
        code, text = network.set_radio("wifi", not enabled)
        if code != 0:
            qt.error(self, "Wi-Fi radio change failed", text or "NetworkManager error")
        self.load_status()
        self.load_wifi()

    def disconnect(self):
        if not qt.confirm(self, "Disconnect", "Disconnect the active network connection?"):
            return
        code, text = network.disconnect()
        if code != 0:
            qt.error(self, "Disconnect failed", text)
        self.load_status()
        self.load_interfaces()

    def restart_nm(self):
        if not qt.confirm(self, "Restart NetworkManager",
                          "Restart NetworkManager? Existing connections will briefly drop."):
            return

        def done(code, text):
            self.load_status()
            self.load_interfaces()
            if code != 0:
                qt.error(self, "Restart failed", text)

        qt.run_async(network.restart, done)

    def run_ping(self, host: str):
        self.diag.setPlainText(f"Pinging {host}…")
        QApplication.processEvents()

        def done(code, text):
            self.diag.setPlainText(text or "No output")

        qt.run_async(lambda: network.ping(host), done)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Aureon Network Manager")
    qt.apply_style(app)
    window = NetworkManager()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
