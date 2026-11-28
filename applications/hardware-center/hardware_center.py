#!/usr/bin/python3
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Aureon Hardware Center — CPU, GPU, storage, memory, and sensor inventory."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, "/usr/lib/python3/dist-packages")

from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QMainWindow, QProgressBar,
                               QPushButton, QTabWidget, QTableWidget,
                               QTableWidgetItem, QTextBrowser, QVBoxLayout,
                               QWidget)

from aureonlib import drivers, hardware, system, util
from aureonlib import qt


class HardwareCenter(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Aureon Hardware Center")
        self.resize(1180, 790)
        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(qt.header("Hardware Center",
                                "Live CPU, GPU, storage, memory, thermal, and driver information"))
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)
        self.tabs.addTab(self.page_cpu(), "CPU")
        self.tabs.addTab(self.page_gpu(), "GPU")
        self.tabs.addTab(self.page_storage(), "Storage")
        self.tabs.addTab(self.page_memory(), "Memory")
        self.tabs.addTab(self.page_sensors(), "Sensors")
        self.timer = QTimer(self)
        self.timer.setInterval(2500)
        self.timer.timeout.connect(self.refresh_live)
        self.timer.start()
        self.refresh_all()

    def tile(self, title: str, value: str = "…", note: str = "") -> tuple[QFrame, QLabel, QLabel]:
        frame = qt.card()
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(2)
        lay.addWidget(qt.label(title, "Muted"))
        v = qt.label(value, "Big")
        v.setWordWrap(True)
        lay.addWidget(v)
        n = qt.label(note, "Muted")
        n.setWordWrap(True)
        lay.addWidget(n)
        return frame, v, n

    # --------------------------------------------------------------- CPU
    def page_cpu(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        grid = QGridLayout()
        grid.setSpacing(12)
        self.cpu_model_tile, self.cpu_model, self.cpu_model_note = self.tile("Processor")
        self.cpu_usage_tile, self.cpu_usage, self.cpu_usage_note = self.tile("Utilization")
        self.cpu_freq_tile, self.cpu_freq, self.cpu_freq_note = self.tile("Frequency")
        self.cpu_temp_tile, self.cpu_temp, self.cpu_temp_note = self.tile("Temperature")
        for i, t in enumerate((self.cpu_model_tile, self.cpu_usage_tile,
                               self.cpu_freq_tile, self.cpu_temp_tile)):
            grid.addWidget(t, i // 2, i % 2)
        lay.addLayout(grid)
        self.cpu_bar = QProgressBar()
        self.cpu_bar.setRange(0, 100)
        lay.addWidget(self.cpu_bar)
        self.cpu_details = QTextBrowser()
        lay.addWidget(self.cpu_details, 1)
        row = QHBoxLayout()
        b = qt.button("Refresh", primary=True)
        b.clicked.connect(self.refresh_all)
        row.addWidget(b)
        tuner = qt.button("Open Performance Tuner")
        tuner.clicked.connect(lambda: self.launch("aureon-performance-tuner", "Performance Tuner"))
        row.addWidget(tuner)
        row.addStretch(1)
        lay.addLayout(row)
        return page

    # --------------------------------------------------------------- GPU
    def page_gpu(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        self.gpu_table = QTableWidget(0, 9)
        self.gpu_table.setHorizontalHeaderLabels(
            ["Vendor", "Model", "Driver", "Utilization", "Temperature",
             "VRAM used", "Power", "Clock", "Fan"])
        self.gpu_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.gpu_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        lay.addWidget(self.gpu_table, 1)
        self.gpu_notes = QTextBrowser()
        self.gpu_notes.setMaximumHeight(220)
        lay.addWidget(self.gpu_notes)
        row = QHBoxLayout()
        b = qt.button("Refresh", primary=True)
        b.clicked.connect(self.refresh_all)
        row.addWidget(b)
        vulkan = qt.button("Vulkan info")
        vulkan.clicked.connect(self.vulkan_info)
        row.addWidget(vulkan)
        nv = qt.button("NVIDIA Settings")
        nv.setEnabled(any(g.vendor == "NVIDIA" for g in hardware.gpu_metrics()) and bool(util.which("nvidia-settings")))
        nv.setToolTip("Requires an NVIDIA GPU and nvidia-settings (proprietary driver).")
        nv.clicked.connect(lambda: self.launch("nvidia-settings", "NVIDIA Settings"))
        row.addWidget(nv)
        row.addStretch(1)
        lay.addLayout(row)
        return page

    # ----------------------------------------------------------- storage
    def page_storage(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        self.disk_table = QTableWidget(0, 9)
        self.disk_table.setHorizontalHeaderLabels(
            ["Device", "Model", "Type", "Filesystem", "Mount", "Size", "Used", "Free", "Health"])
        self.disk_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.disk_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        lay.addWidget(self.disk_table, 1)
        row = QHBoxLayout()
        b = qt.button("Refresh", primary=True)
        b.clicked.connect(self.refresh_all)
        row.addWidget(b)
        smart = qt.button("SMART details")
        smart.clicked.connect(self.smart_details)
        row.addWidget(smart)
        row.addStretch(1)
        lay.addLayout(row)
        return page

    # ------------------------------------------------------------ memory
    def page_memory(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        grid = QGridLayout()
        grid.setSpacing(12)
        self.mem_total_tile, self.mem_total, self.mem_total_note = self.tile("Installed RAM")
        self.mem_used_tile, self.mem_used, self.mem_used_note = self.tile("In use")
        self.mem_avail_tile, self.mem_avail, self.mem_avail_note = self.tile("Available")
        self.swap_tile, self.swap, self.swap_note = self.tile("Swap")
        for i, t in enumerate((self.mem_total_tile, self.mem_used_tile,
                               self.mem_avail_tile, self.swap_tile)):
            grid.addWidget(t, i // 2, i % 2)
        lay.addLayout(grid)
        self.mem_bar = QProgressBar()
        self.mem_bar.setRange(0, 100)
        lay.addWidget(self.mem_bar)
        self.mem_view = QTextBrowser()
        lay.addWidget(self.mem_view, 1)
        return page

    # ----------------------------------------------------------- sensors
    def page_sensors(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        self.sensor_view = QTextBrowser()
        lay.addWidget(self.sensor_view, 1)
        row = QHBoxLayout()
        b = qt.button("Refresh", primary=True)
        b.clicked.connect(self.refresh_all)
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        return page

    # ------------------------------------------------------------ refresh
    def launch(self, program: str, title: str):
        if not util.which(program) or not QProcess.startDetached(program, []):
            qt.error(self, title, f"{program} is not installed or could not be started.")

    def refresh_all(self):
        self.summary = system.summary()
        cpu = self.summary["cpu"]
        f = hardware.cpu_frequency()
        temps = system.temperatures()
        self.cpu_model.setText(cpu.model)
        self.cpu_model_note.setText(f"{cpu.cores} cores / {cpu.threads} threads · {cpu.architecture}")
        self.cpu_freq.setText(f"{f.cur_khz/1000:.0f} MHz" if f.cur_khz else "not exposed")
        self.cpu_freq_note.setText(f"governor {f.governor or 'N/A'} · {f.driver or 'driver N/A'}")
        self.cpu_temp.setText(f"{max(t.celsius for t in temps):.0f} °C" if temps else "No sensor")
        self.cpu_temp_note.setText("Package / thermal zone maximum")
        self.cpu_details.setHtml(
            f"<h3>{cpu.model}</h3>"
            f"<p>{cpu.cores} physical cores · {cpu.threads} threads · {cpu.architecture}</p>"
            f"<p>Scaling driver: {f.driver or 'none'} · governor: {f.governor or 'none'}<br>"
            f"Available governors: {', '.join(f.governors) or 'not exposed'}<br>"
            f"Frequency range: {f.min_khz/1000:.0f}–{f.max_khz/1000:.0f} MHz<br>"
            f"Energy Performance Preference: {f.epp or 'not exposed'}</p>"
            f"<p>Microcode and kernel: {self.summary['kernel']['release']}</p>")
        self.load_gpus()
        self.load_storage()
        self.load_memory()
        self.load_sensors()
        self.refresh_live()

    def refresh_live(self):
        if not self.isVisible():
            return
        cpu = system.cpu_info()
        mem = system.memory_info()
        self.cpu_usage.setText(f"{cpu.usage_percent:.0f}%")
        self.cpu_usage_note.setText(f"{cpu.max_mhz:.0f} MHz current")
        self.cpu_bar.setValue(int(cpu.usage_percent))
        self.mem_used.setText(util.human_bytes(mem.used))
        self.mem_used_note.setText(f"{mem.percent:.1f}% in use")
        self.mem_bar.setValue(int(mem.percent))

    def load_gpus(self):
        metrics = hardware.gpu_metrics()
        self.gpu_table.setRowCount(len(metrics))
        for i, g in enumerate(metrics):
            vals = [g.vendor, g.name, g.driver or "—",
                    f"{g.utilization:.0f}%" if g.utilization is not None else "—",
                    f"{g.temperature:.0f} °C" if g.temperature is not None else "—",
                    (f"{util.human_bytes(g.vram_used)} / {util.human_bytes(g.vram_total)}"
                     if g.vram_total else "—"),
                    f"{g.power:.0f} W" if g.power is not None else "—",
                    f"{g.clock:.0f} MHz" if g.clock is not None else "—",
                    f"{g.fan:.0f}%" if g.fan is not None else "—"]
            for j, v in enumerate(vals):
                self.gpu_table.setItem(i, j, QTableWidgetItem(str(v)))
        notes = ["<h3>Graphics stack</h3>"]
        state = drivers.detect()
        for d in state:
            notes.append(f"<p><b>{d.vendor} {d.model}</b><br>{d.status}<br>{d.recommendation}</p>")
        if self.summary.get("renderer"):
            notes.append(f"<p>OpenGL renderer: {self.summary['renderer']}</p>")
        notes.append("<p>GPU clock, voltage, and fan writes are not exposed by Hardware Center. "
                     "Use Performance Tuner only for capabilities the driver declares.</p>")
        self.gpu_notes.setHtml("".join(notes))

    def load_storage(self):
        disks = system.disks()
        self.disk_table.setRowCount(len(disks))
        for i, d in enumerate(disks):
            total = d.used + d.free
            vals = [d.name, d.model or "—", "HDD" if d.rotational else "SSD/NVMe",
                    d.fstype or "—", d.mountpoint or "—", util.human_bytes(total),
                    util.human_bytes(d.used), util.human_bytes(d.free),
                    "click SMART" if d.mountpoint else "—"]
            for j, v in enumerate(vals):
                self.disk_table.setItem(i, j, QTableWidgetItem(str(v)))

    def load_memory(self):
        m = self.summary["memory"]
        self.mem_total.setText(util.human_bytes(m.total))
        self.mem_total_note.setText(f"swap {util.human_bytes(m.swap_total)}")
        self.mem_avail.setText(util.human_bytes(m.available))
        self.mem_avail_note.setText("available to applications")
        self.swap.setText(util.human_bytes(m.swap_used))
        self.swap_note.setText("swap in use")
        self.mem_view.setHtml(
            f"<p><b>Physical memory</b>: {util.human_bytes(m.total)}<br>"
            f"<b>Used</b>: {util.human_bytes(m.used)} ({m.percent:.1f}%)<br>"
            f"<b>Available</b>: {util.human_bytes(m.available)}<br>"
            f"<b>Swap</b>: {util.human_bytes(m.swap_used)} / {util.human_bytes(m.swap_total)}</p>"
            "<p>Values come from psutil or /proc/meminfo. Aureon does not reserve or hide memory.</p>")

    def load_sensors(self):
        rows = ["<h3>Temperatures</h3>"]
        for t in system.temperatures():
            limit = f" (high {t.high:.0f} °C)" if t.high else ""
            crit = f" (critical {t.critical:.0f} °C)" if t.critical else ""
            rows.append(f"<p>{t.label or 'sensor'}: <b>{t.celsius:.1f} °C</b>{limit}{crit}</p>")
        rows.append("<h3>Fans</h3>")
        fans = hardware.fans()
        if fans:
            for fan in fans:
                rows.append(f"<p>{fan.label}: {fan.rpm} RPM</p>")
        else:
            rows.append("<p>No fan tachometer is exposed.</p>")
        throttle = hardware.thermal_throttle()
        counters = throttle.pop("_throttle_counters", {})
        if counters:
            rows.append("<h3>Throttle counters</h3>")
            for key, value in counters.items():
                rows.append(f"<p>{key}: {value}</p>")
        rows.append("<p>Firmware thermal protection is never disabled. "
                    "Aureon only reads these sensors.</p>")
        self.sensor_view.setHtml("".join(rows))

    def vulkan_info(self):
        if not util.which("vulkaninfo"):
            qt.info(self, "Vulkan tools not installed", "Install vulkan-tools to run this diagnostic.")
            return

        def work():
            code, out, err = util.run(["vulkaninfo", "--summary"], timeout=60)
            return code, (out + err)[:12000]

        qt.show_output(self, "Vulkan information", work)

    def smart_details(self):
        row = self.disk_table.currentRow()
        if row < 0:
            qt.info(self, "Select a drive", "Select a drive in the table first.")
            return
        dev = self.disk_table.item(row, 0).text()
        if not dev:
            return
        device = dev if dev.startswith("/dev/") else f"/dev/{dev}"
        def work():
            sh = hardware.smart_info(device)
            if sh.error:
                return 1, sh.error
            text = [f"Device: {sh.device}", f"Model: {sh.model or 'unknown'}",
                    f"Health: {'PASSED' if sh.healthy else 'FAILED' if sh.healthy is False else 'unknown'}",
                    f"Temperature: {sh.temperature if sh.temperature is not None else 'n/a'} °C",
                    f"Power-on hours: {sh.power_on_hours if sh.power_on_hours is not None else 'n/a'}",
                    f"NVMe percentage used: {sh.percentage_used if sh.percentage_used is not None else 'n/a'}"]
            for a in sh.attributes[:30]:
                text.append(f"{a[0]:>3} {a[1]}: {a[2]}")
            return 0, "\n".join(text)
        qt.show_output(self, f"SMART — {device}", work)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Aureon Hardware Center")
    qt.apply_style(app)
    window = HardwareCenter()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
