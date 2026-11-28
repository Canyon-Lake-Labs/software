#!/usr/bin/python3
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Aureon Laptop Manager — battery, power, display, radios, and diagnostics."""
from __future__ import annotations

import sys

sys.path.insert(0, "/usr/lib/python3/dist-packages")

from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QMainWindow, QProgressBar,
                               QPushButton, QSlider, QTabWidget, QTableWidget,
                               QTableWidgetItem, QTextBrowser, QVBoxLayout,
                               QWidget)

from aureonlib import hardware, network, system, util
from aureonlib import qt


class LaptopManager(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Aureon Laptop Manager")
        self.resize(1100, 760)
        self._updating = False
        self._busy = False
        self._wifi_on = False
        self._bt_on = False
        self._brightness_timer = self._led_timer = None
        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(qt.header("Laptop Manager",
                                "Battery health, brightness, power profiles, and laptop hardware"))
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)
        self.tabs.addTab(self.page_overview(), "Overview")
        self.tabs.addTab(self.page_power(), "Power")
        self.tabs.addTab(self.page_display(), "Display")
        self.tabs.addTab(self.page_connectivity(), "Connectivity")
        self.tabs.addTab(self.page_diagnostics(), "Diagnostics")
        self._brightness_timer = qt.debounce(self, 250, self._apply_brightness)
        self._led_timer = qt.debounce(self, 250, self._apply_led)
        self.timer = QTimer(self)
        self.timer.setInterval(4000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        QTimer.singleShot(100, self.refresh)

    def tile(self, title: str, value: str = "…", note: str = "") -> tuple[QFrame, QLabel, QLabel]:
        frame = qt.card()
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(2)
        lay.addWidget(qt.label(title, "Muted"))
        value_label = qt.label(value, "Big")
        value_label.setWordWrap(True)
        lay.addWidget(value_label)
        note_label = qt.label(note, "Muted")
        note_label.setWordWrap(True)
        lay.addWidget(note_label)
        return frame, value_label, note_label

    def page_overview(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        grid = QGridLayout()
        grid.setSpacing(12)
        self.battery_tile, self.battery_value, self.battery_note = self.tile("Battery")
        self.ac_tile, self.ac_value, self.ac_note = self.tile("Power source")
        self.health_tile, self.health_value, self.health_note = self.tile("Battery health")
        self.cpu_tile, self.cpu_value, self.cpu_note = self.tile("Processor")
        self.gpu_tile, self.gpu_value, self.gpu_note = self.tile("Graphics")
        self.thermal_tile, self.thermal_value, self.thermal_note = self.tile("Thermals")
        for i, tile in enumerate((self.battery_tile, self.ac_tile, self.health_tile,
                                  self.cpu_tile, self.gpu_tile, self.thermal_tile)):
            grid.addWidget(tile, i // 3, i % 3)
        lay.addLayout(grid)
        self.battery_bar = QProgressBar()
        self.battery_bar.setRange(0, 100)
        lay.addWidget(self.battery_bar)
        lay.addWidget(qt.label("This page reads the kernel's power_supply, hwmon, and cpufreq "
                               "interfaces. Missing hardware is reported as unavailable, not simulated.", "Muted"))
        lay.addStretch(1)
        return page

    def page_power(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.addWidget(qt.label("Power profile", "Section"))
        note = qt.label("Aureon uses power-profiles-daemon as the single default policy owner. "
                        "TLP, tuned, thermald, and auto-cpufreq are detected and conflicts are shown. "
                        "Only one policy daemon should be active.", "Muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.power_combo = QComboBox()
        lay.addWidget(self.power_combo)
        row = QHBoxLayout()
        self.power_apply = qt.button("Apply power profile", primary=True)
        self.power_apply.clicked.connect(self.apply_power)
        row.addWidget(self.power_apply)
        refresh = qt.button("Refresh")
        refresh.clicked.connect(self.refresh)
        row.addWidget(refresh)
        row.addStretch(1)
        lay.addLayout(row)
        self.power_status = qt.label("", "Muted")
        self.power_status.setWordWrap(True)
        lay.addWidget(self.power_status)
        self.daemon_view = QTextBrowser()
        lay.addWidget(self.daemon_view, 1)
        return page

    def page_display(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.addWidget(qt.label("Screen brightness", "Section"))
        self.brightness_combo = QComboBox()
        lay.addWidget(self.brightness_combo)
        self.brightness_slider = QSlider(Qt.Orientation.Horizontal)
        self.brightness_slider.setRange(1, 100)
        self.brightness_slider.valueChanged.connect(self.brightness_changed)
        lay.addWidget(self.brightness_slider)
        self.brightness_status = qt.label("", "Muted")
        lay.addWidget(self.brightness_status)
        lay.addWidget(qt.hline())
        lay.addWidget(qt.label("Keyboard backlight", "Section"))
        self.led_combo = QComboBox()
        lay.addWidget(self.led_combo)
        self.led_slider = QSlider(Qt.Orientation.Horizontal)
        self.led_slider.setRange(0, 100)
        self.led_slider.valueChanged.connect(self.led_changed)
        lay.addWidget(self.led_slider)
        self.led_status = qt.label("", "Muted")
        lay.addWidget(self.led_status)
        lay.addStretch(1)
        return page

    def page_connectivity(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.addWidget(qt.label("Radios", "Section"))
        self.wifi_label = qt.label("Wi-Fi: …", "Big")
        self.bt_label = qt.label("Bluetooth: …", "Big")
        lay.addWidget(self.wifi_label)
        lay.addWidget(self.bt_label)
        row = QHBoxLayout()
        self.wifi_btn = qt.button("Enable Wi-Fi")
        self.wifi_btn.clicked.connect(lambda: self.toggle_radio("wifi"))
        row.addWidget(self.wifi_btn)
        self.bt_btn = qt.button("Enable Bluetooth")
        self.bt_btn.clicked.connect(lambda: self.toggle_bluetooth())
        row.addWidget(self.bt_btn)
        open_nm = qt.button("Open Network Manager", primary=True)
        open_nm.clicked.connect(self.open_network_manager)
        row.addWidget(open_nm)
        row.addStretch(1)
        lay.addLayout(row)
        self.rfkill_view = QTextBrowser()
        lay.addWidget(self.rfkill_view, 1)
        return page

    def page_diagnostics(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        self.diag_view = QTextBrowser()
        lay.addWidget(self.diag_view, 1)
        row = QHBoxLayout()
        b = qt.button("Refresh diagnostics", primary=True)
        b.clicked.connect(self.refresh)
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        return page

    def refresh(self):
        """Probe hardware on a worker thread; the GUI thread only paints."""
        if not self.isVisible() or self._busy:
            return
        self._busy = True
        qt.run_async(self.gather, self._gathered)

    def gather(self):
        try:
            wifi = network.status()["wifi"] if network.available() else None
        except Exception:
            wifi = None
        return 0, {
            "bats": hardware.batteries(), "ac": hardware.ac_online(),
            "cpu": system.cpu_info(), "gpus": hardware.gpu_metrics(),
            "temps": system.temperatures(), "fans": hardware.fans(),
            "power_current": hardware.current_power_profile(),
            "power_profiles": [p.name for p in hardware.power_profiles()],
            "daemons": hardware.power_daemons(),
            "backlights": hardware.backlights(), "leds": hardware.keyboard_leds(),
            "wifi": wifi, "bt": hardware.bluetooth_powered(),
            "rfkill": hardware.rfkill_state(), "freq": hardware.cpu_frequency(),
        }

    def _gathered(self, code, data):
        self._busy = False
        if code != 0 or not isinstance(data, dict):
            self.power_status.setText(f"Hardware probe failed: {data}")
            return
        self._updating = True
        try:
            self.show_overview(data)
            self.load_power(data)
            self.load_display(data)
            self.load_connectivity(data)
            self.load_diagnostics(data)
        finally:
            self._updating = False

    def show_overview(self, d):
        bats, ac = d["bats"], d["ac"]
        if bats:
            b = bats[0]
            self.battery_value.setText(f"{b.percentage:.0f}%")
            self.battery_note.setText(f"{b.status} · {b.time_left or 'time estimate unavailable'}")
            self.battery_bar.setValue(int(b.percentage))
            self.health_value.setText(f"{b.health:.1f}%" if b.health else "Not exposed")
            bits = [f"{b.cycles} cycles" if b.cycles else "cycle count not exposed"]
            if b.wh_design:
                bits.append(f"design {b.wh_design:.1f} Wh")
            self.health_note.setText(" · ".join(bits))
        else:
            self.battery_value.setText("No battery")
            self.battery_note.setText("This appears to be a desktop or a VM without a battery.")
            self.battery_bar.setValue(0)
            self.health_value.setText("N/A")
            self.health_note.setText("Battery health requires hardware support.")
        if ac is True:
            self.ac_value.setText("AC connected")
            self.ac_note.setText("External power is connected")
        elif ac is False:
            self.ac_value.setText("On battery")
            self.ac_note.setText("No external power detected")
        else:
            self.ac_value.setText("No AC adapter")
            self.ac_note.setText("Desktop or VM without a power-supply device")
        cpu = d["cpu"]
        self.cpu_value.setText(f"{cpu.usage_percent:.0f}% · {cpu.max_mhz:.0f} MHz")
        self.cpu_note.setText(f"{cpu.cores} cores / {cpu.threads} threads")
        gpus = d["gpus"]
        if gpus:
            g = gpus[0]
            self.gpu_value.setText(g.name)
            bits = [g.vendor]
            if g.temperature is not None:
                bits.append(f"{g.temperature:.0f} °C")
            if g.utilization is not None:
                bits.append(f"{g.utilization:.0f}%")
            self.gpu_note.setText(" · ".join(bits))
        else:
            self.gpu_value.setText("No GPU metric")
            self.gpu_note.setText("Install pciutils and mesa-utils for details.")
        temps, fans = d["temps"], d["fans"]
        if temps:
            self.thermal_value.setText(f"{max(t.celsius for t in temps):.0f} °C")
            self.thermal_note.setText(f"{len(temps)} sensors" + (f" · {len(fans)} fans" if fans else ""))
        else:
            self.thermal_value.setText("No sensor")
            self.thermal_note.setText("Load the coretemp/k10temp driver if supported.")

    def load_power(self, d):
        current = d["power_current"]
        profiles = d["power_profiles"]
        self.power_combo.setEnabled(bool(profiles))
        self.power_apply.setEnabled(bool(profiles))
        if not self.power_combo.hasFocus() and not self.power_combo.view().isVisible():
            self.power_combo.clear()
            for p in profiles:
                self.power_combo.addItem(p.replace("-", " ").title(), p)
            idx = self.power_combo.findData(current)
            if idx >= 0:
                self.power_combo.setCurrentIndex(idx)
        if profiles:
            self.power_status.setText(
                f"Active: {current or 'unknown'}. "
                "Power profiles are changed immediately and are not applied at boot.")
        else:
            self.power_status.setText(
                "power-profiles-daemon is not running or not installed, so no profile "
                "can be selected on this system.")
        daemons = d["daemons"]
        lines = ["<h3>Power management daemons</h3>"]
        for name, state in daemons.items():
            lines.append(f"<p><b>{name}</b>: {state}</p>")
        if daemons.get("tlp") == "active" and daemons.get("power-profiles-daemon") == "active":
            lines.append("<p style='color:#ffb86b'><b>Conflict:</b> TLP and "
                         "power-profiles-daemon are both active. Disable one.</p>")
        lines.append("<p>Recommended: power-profiles-daemon + upower only. "
                     "TLP/auto-cpufreq are optional and mutually exclusive.</p>")
        self.daemon_view.setHtml("".join(lines))

    @staticmethod
    def _sync_combo(combo: QComboBox, items: list[tuple[str, str]]):
        """Repopulate only when the device list changed, keeping the selection."""
        if [(combo.itemText(i), combo.itemData(i)) for i in range(combo.count())] == items:
            return
        selected = combo.currentData()
        combo.clear()
        for text, data in items:
            combo.addItem(text, data)
        idx = combo.findData(selected)
        combo.setCurrentIndex(idx if idx >= 0 else 0)

    def load_display(self, d):
        backlights = d["backlights"]
        self._sync_combo(self.brightness_combo,
                         [(f"{b.device} ({b.maximum} levels)", b.device) for b in backlights])
        if backlights:
            b = next((x for x in backlights if x.device == self.brightness_combo.currentData()),
                     backlights[0])
            if not self.brightness_slider.isSliderDown() and not self._brightness_timer.isActive():
                self.brightness_slider.setValue(b.percent)
            self.brightness_status.setText(f"Current: {b.percent}% · kernel: {b.actual_brightness}/{b.maximum}")
            self.brightness_slider.setEnabled(True)
        else:
            self.brightness_slider.setEnabled(False)
            self.brightness_status.setText("No backlight device exposed by the kernel.")
        leds = d["leds"]
        self._sync_combo(self.led_combo, [(led.name, led.device) for led in leds])
        if leds:
            led = next((x for x in leds if x.device == self.led_combo.currentData()), leds[0])
            if not self.led_slider.isSliderDown() and not self._led_timer.isActive() and led.maximum:
                self.led_slider.setValue(round(led.brightness * 100 / led.maximum))
            self.led_status.setText(f"{led.name}: {led.brightness}/{led.maximum}")
            self.led_slider.setEnabled(True)
        else:
            self.led_slider.setEnabled(False)
            self.led_status.setText("No keyboard backlight or LED is exposed.")

    def load_connectivity(self, d):
        wifi, bt = d["wifi"], d["bt"]
        if wifi is None:
            self.wifi_label.setText("Wi-Fi: NetworkManager unavailable")
            self.wifi_btn.setEnabled(False)
        else:
            self.wifi_label.setText(f"Wi-Fi: {'enabled' if wifi else 'disabled'}")
            self.wifi_btn.setText("Disable Wi-Fi" if wifi else "Enable Wi-Fi")
            self.wifi_btn.setEnabled(True)
        self._wifi_on = bool(wifi)
        self._bt_on = bt
        have_bt = bool(util.which("bluetoothctl"))
        self.bt_btn.setEnabled(have_bt)
        self.bt_label.setText(f"Bluetooth: {'powered' if bt else 'off'}" if have_bt
                              else "Bluetooth: bluetoothctl not installed")
        self.bt_btn.setText("Disable Bluetooth" if bt else "Enable Bluetooth")
        rows = ["<h3>rfkill</h3>"]
        for dev in d["rfkill"]:
            rows.append(f"<p><b>{dev['name']}</b> ({dev['type']}) · "
                        f"soft {'unblocked' if dev['soft'] else 'blocked'} · "
                        f"hard {'unblocked' if dev['hard'] else 'blocked'}</p>")
        if len(rows) == 1:
            rows.append("<p>No rfkill devices found.</p>")
        self.rfkill_view.setHtml("".join(rows))

    def load_diagnostics(self, d):
        bats, gpus = d["bats"], d["gpus"]
        rows = ["<h3>Laptop hardware</h3>"]
        rows.append(f"<p>Battery devices: {len(bats)} · backlights: {len(d['backlights'])} · "
                    f"keyboard LEDs: {len(d['leds'])}</p>")
        for b in bats:
            health = f"{b.health:.1f}%" if b.health else "N/A"
            cycles = b.cycles if b.cycles else "N/A"
            energy = (f"{b.wh_now:.1f} / {b.wh_full:.1f} Wh"
                      if b.wh_now is not None and b.wh_full is not None else "N/A")
            watts = f"{b.watts:.1f} W" if b.watts is not None else "N/A"
            volts = f"{b.voltage:.2f} V" if b.voltage else "N/A"
            rows.append(f"<p><b>{b.name}</b><br>Status {b.status} · {b.percentage:.0f}% · "
                        f"health {health} · cycles {cycles}<br>"
                        f"Energy {energy} · power {watts} · voltage {volts}</p>")
        rows.append("<h3>CPU frequency</h3>")
        f = d["freq"]
        rows.append(f"<p>Governor {f.governor or 'N/A'} · driver {f.driver or 'N/A'} · "
                    f"{f.cur_khz/1000:.0f} MHz · available {', '.join(f.governors) or 'N/A'}</p>")
        rows.append("<h3>GPU</h3>")
        for g in gpus:
            rows.append(f"<p><b>{g.vendor} {g.name}</b> · {g.driver or 'driver N/A'} · "
                        f"{f'{g.temperature:.0f}' if g.temperature is not None else 'N/A'} °C · "
                        f"VRAM {util.human_bytes(g.vram_total) if g.vram_total else 'N/A'}</p>")
        rows.append("<h3>Sensors</h3>")
        for t in d["temps"][:20]:
            rows.append(f"<p>{t.label}: {t.celsius:.1f} °C</p>")
        for fan in d["fans"][:10]:
            rows.append(f"<p>{fan.label}: {fan.rpm} RPM</p>")
        self.diag_view.setHtml("".join(rows))

    def apply_power(self):
        name = self.power_combo.currentData()
        if not name:
            return
        if not qt.confirm(self, "Change power profile",
                          f"Switch the power profile to {name}?\n\n"
                          "This changes CPU/GPU power policy for the current session. "
                          "It is not saved as a boot-time overclock."):
            return
        self.power_status.setText("Applying…")

        def work():
            return hardware.set_power_profile(name)

        def done(code, text):
            self.power_status.setText(f"Applied {name}." if code == 0 else f"Failed (exit {code}).")
            if code != 0:
                qt.error(self, "Power profile failed", text or "No output")
            self.refresh()

        qt.run_async(work, done)

    def brightness_changed(self, value: int):
        if self._updating or not self.brightness_combo.currentData():
            return
        self.brightness_status.setText(f"Setting {value}%…")
        self._brightness_timer.start()   # one privileged write after the slider settles

    def _apply_brightness(self):
        device, value = self.brightness_combo.currentData(), self.brightness_slider.value()
        if not device:
            return

        def done(code, text):
            self.brightness_status.setText(f"{value}%" if code == 0 else f"Failed: {text}")

        qt.run_async(lambda: hardware.set_backlight(device, value), done)

    def led_changed(self, value: int):
        if self._updating or not self.led_combo.currentData():
            return
        self.led_status.setText(f"Setting {value}%…")
        self._led_timer.start()

    def _apply_led(self):
        device, value = self.led_combo.currentData(), self.led_slider.value()
        led = next((x for x in hardware.keyboard_leds() if x.device == device), None)
        if not led:
            return
        raw = round(led.maximum * value / 100)

        def done(code, text):
            self.led_status.setText(f"{value}%" if code == 0 else f"Failed: {text}")

        qt.run_async(lambda: hardware.set_led(device, raw), done)

    def _radio_done(self, title: str):
        def done(code, text):
            if code != 0:
                qt.error(self, title, text or "The backend returned an error.")
            self.refresh()
        return done

    def toggle_radio(self, kind: str):
        target = not self._wifi_on
        qt.run_async(lambda: network.set_radio(kind, target), self._radio_done("Radio change failed"))

    def toggle_bluetooth(self):
        target = not self._bt_on
        qt.run_async(lambda: hardware.set_bluetooth_power(target),
                     self._radio_done("Bluetooth change failed"))

    def open_network_manager(self):
        if not QProcess.startDetached("aureon-network-manager", []):
            qt.error(self, "Network Manager", "aureon-network-manager could not be started.")


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Aureon Laptop Manager")
    qt.apply_style(app)
    window = LaptopManager()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
