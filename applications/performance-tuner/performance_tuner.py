#!/usr/bin/python3
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Aureon Performance Tuner — safe, capability-gated hardware tuning."""
from __future__ import annotations

import sys

sys.path.insert(0, "/usr/lib/python3/dist-packages")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox,
                               QFormLayout, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMainWindow, QPushButton,
                               QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

from aureonlib import hardware, system, tuning, util
from aureonlib import qt


class CustomProfileDialog(QDialog):
    def __init__(self, parent, profile: tuning.TuningProfile | None = None):
        super().__init__(parent)
        self.setWindowTitle("Custom tuning profile")
        self.resize(520, 300)
        self.caps = tuning.capabilities()
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(profile.name if profile and profile.name != "Custom" else "My profile")
        self.power = QComboBox()
        self.power.addItem("Leave unchanged", "")
        for p in self.caps["power_profile_names"]:
            self.power.addItem(p, p)
        self.governor = QComboBox()
        self.governor.addItem("Leave unchanged", "")
        for g in self.caps["governors"]:
            self.governor.addItem(g, g)
        self.epp = QComboBox()
        self.epp.addItem("Leave unchanged", "")
        for e in self.caps["epp_options"]:
            self.epp.addItem(e, e)
        form.addRow("Profile name", self.name)
        form.addRow("Power profile", self.power)
        form.addRow("CPU governor", self.governor)
        form.addRow("Energy preference", self.epp)
        lay.addLayout(form)
        note = qt.label("Only choices exposed by this kernel are listed. "
                        "Voltage, fan curves, and clock offsets are intentionally unavailable.", "Muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save |
                               QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)

    def result_profile(self) -> tuning.TuningProfile:
        return tuning.TuningProfile(
            self.name.text().strip() or "Custom",
            "User-created profile; applied manually.",
            self.power.currentData(), self.governor.currentData(), self.epp.currentData())


class PerformanceTuner(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Aureon Performance Tuner")
        self.resize(1120, 780)
        self.caps = tuning.capabilities()
        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(qt.header("Performance Tuner",
                                "Thermals and monitoring are always on. Tuning is explicit and never automatic."))
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)
        self.tabs.addTab(self.page_profiles(), "Profiles")
        self.tabs.addTab(self.page_cpu(), "CPU")
        self.tabs.addTab(self.page_gpu(), "GPU")
        self.tabs.addTab(self.page_thermal(), "Thermals")
        self.refresh()

    def page_profiles(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        warning = qt.card()
        wl = QVBoxLayout(warning)
        wl.setContentsMargins(16, 12, 16, 12)
        wl.addWidget(qt.label("Safety model", "Section"))
        text = qt.label("Aureon never applies tuning at boot. Only kernel-exposed CPU governors, "
                        "energy preferences, and power-profiles-daemon profiles are written. "
                        "No voltage, fan curve, or GPU clock writes are performed. "
                        "Reset restores the state captured before the first change.", "Muted")
        text.setWordWrap(True)
        wl.addWidget(text)
        lay.addWidget(warning)

        self.profile_combo = QComboBox()
        for name in tuning.PROFILES:
            p = tuning.profiles()[name]
            self.profile_combo.addItem(f"{name} — {p.description}", name)
        balanced = self.profile_combo.findData("Balanced")
        if balanced >= 0:
            self.profile_combo.setCurrentIndex(balanced)
        lay.addWidget(self.profile_combo)
        row = QHBoxLayout()
        apply = qt.button("Apply profile", primary=True)
        apply.clicked.connect(self.apply_profile)
        row.addWidget(apply)
        reset = qt.button("Reset to captured defaults")
        reset.clicked.connect(self.reset_defaults)
        row.addWidget(reset)
        custom = qt.button("Edit custom profile…")
        custom.clicked.connect(self.edit_custom)
        row.addWidget(custom)
        row.addStretch(1)
        lay.addLayout(row)
        self.profile_status = qt.label("", "Muted")
        self.profile_status.setWordWrap(True)
        lay.addWidget(self.profile_status)
        self.cap_view = QTextBrowser()
        lay.addWidget(self.cap_view, 1)
        return page

    def page_cpu(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        f = hardware.cpu_frequency()
        self.cpu_view = QTextBrowser()
        lay.addWidget(self.cpu_view, 1)
        lay.addWidget(qt.label("Changes are made through the fixed aureon-helper; "
                               "unsupported governors are rejected by the helper.", "Muted"))
        return page

    def page_gpu(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        self.gpu_view = QTextBrowser()
        lay.addWidget(self.gpu_view, 1)
        lay.addWidget(qt.label("GPU monitoring is read-only in v1.2. "
                               "Fan and clock controls are shown only where a future driver "
                               "interface can be validated; they are not emulated.", "Muted"))
        return page

    def page_thermal(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 18, 22, 18)
        self.thermal_view = QTextBrowser()
        lay.addWidget(self.thermal_view, 1)
        return page

    def load_caps(self):
        c = self.caps
        daemons = c["daemons"]
        rows = ["<h3>Detected capabilities</h3><table cellspacing='8'>"]
        for label, ok in (("CPU frequency scaling", c["cpu_governor"]),
                          ("Energy Performance Preference", c["cpu_epp"]),
                          ("power-profiles-daemon", c["power_profiles"]),
                          ("Battery", c["battery"]),
                          ("Fan sensors", c["fans"]),
                          ("NVIDIA GPU", c["nvidia"]),
                          ("AMD GPU", c["amd"]),
                          ("Intel GPU", c["intel"])):
            rows.append(f"<tr><td>{label}</td><td><b>{'available' if ok else 'not exposed'}</b></td></tr>")
        rows.append("</table><h3>Governors</h3><p>" + (", ".join(c["governors"]) or "unavailable") + "</p>")
        rows.append("<h3>Power daemons</h3>")
        for name, state in daemons.items():
            rows.append(f"<p>{name}: {state}</p>")
        if daemons.get("tlp") == "active" and daemons.get("power-profiles-daemon") == "active":
            rows.append("<p style='color:#ffb86b'><b>Conflict:</b> TLP and power-profiles-daemon are both active.</p>")
        rows.append("<h3>GPU tuning</h3><p>No driver-specific GPU tuning interface is enabled in v1.2. "
                    "GPU telemetry is available in the GPU tab.</p>")
        self.cap_view.setHtml("".join(rows))

        f = hardware.cpu_frequency()
        self.cpu_view.setHtml(
            f"<h3>Current CPU policy</h3><p>Governor: <b>{f.governor or 'not exposed'}</b><br>"
            f"Driver: {f.driver or 'not exposed'}<br>"
            f"Current: {f.cur_khz/1000:.0f} MHz · range {f.min_khz/1000:.0f}–{f.max_khz/1000:.0f} MHz<br>"
            f"EPP: {f.epp or 'not exposed'}</p>"
            f"<p>Available governors: {', '.join(f.governors) or 'none'}</p>"
            "<p>CPU model: " + system.cpu_info().model + "</p>")

        gpus = hardware.gpu_metrics()
        rows = ["<h3>GPU telemetry</h3>"]
        for g in gpus:
            rows.append(f"<p><b>{g.vendor} {g.name}</b><br>Driver {g.driver or 'n/a'} · "
                        f"utilization {g.utilization if g.utilization is not None else 'n/a'}% · "
                        f"temperature {g.temperature if g.temperature is not None else 'n/a'} °C · "
                        f"power {g.power if g.power is not None else 'n/a'} W<br>"
                        f"VRAM {util.human_bytes(g.vram_used)} / {util.human_bytes(g.vram_total)}</p>")
        if not gpus:
            rows.append("<p>No GPU telemetry available.</p>")
        if any(g.vendor == "NVIDIA" for g in gpus):
            rows.append("<p>NVIDIA: monitoring via nvidia-smi. Clock offsets, voltage, and fan control "
                        "are not enabled.</p>")
        if any(g.vendor == "AMD" for g in gpus):
            rows.append("<p>AMD: telemetry via amdgpu sysfs. No overdrive writes are attempted.</p>")
        if any(g.vendor == "Intel" for g in gpus):
            rows.append("<p>Intel: frequency and thermal telemetry via i915/xe sysfs. Read-only.</p>")
        self.gpu_view.setHtml("".join(rows))
        self.load_thermal()

    def load_thermal(self):
        rows = ["<h3>Thermal monitor</h3>"]
        for t in system.temperatures():
            rows.append(f"<p><b>{t.label}</b>: {t.celsius:.1f} °C"
                        + (f" · high {t.high:.0f} °C" if t.high else "")
                        + (f" · critical {t.critical:.0f} °C" if t.critical else "") + "</p>")
        for fan in hardware.fans():
            rows.append(f"<p>{fan.label}: {fan.rpm} RPM</p>")
        rows.append("<p>Firmware thermal limits remain active. Aureon does not disable throttling.</p>")
        self.thermal_view.setHtml("".join(rows))

    def refresh(self):
        self.caps = tuning.capabilities()
        self.load_caps()

    def apply_profile(self):
        name = self.profile_combo.currentData()
        profile = tuning.profiles()[name]
        ok, notes = tuning.validate(profile)
        if not ok:
            qt.error(self, "Unsupported on this system", "\n".join(notes))
            return
        detail = (f"Apply the {name} profile?\n\n"
                  f"Power profile: {profile.power_profile or 'unchanged'}\n"
                  f"CPU governor: {profile.governor or 'unchanged'}\n"
                  f"EPP: {profile.epp or 'unchanged'}\n\n"
                  "This is a manual change for the current session. It is not saved to boot.")
        if not qt.confirm(self, "Apply tuning profile", detail):
            return
        self.profile_status.setText("Applying…")
        QApplication.processEvents()

        def done(code, text):
            self.profile_status.setText("Profile applied." if code == 0 else f"Failed (exit {code}).")
            if code != 0:
                qt.error(self, "Tuning failed", text or "No output")
            self.refresh()

        qt.run_async(lambda: tuning.apply(profile), done)

    def reset_defaults(self):
        if not tuning.defaults():
            qt.info(self, "No saved defaults", "No defaults were captured yet. Apply a profile first.")
            return
        if not qt.confirm(self, "Reset tuning",
                          "Restore the CPU governor, EPP, and power profile captured before "
                          "the first tuning change?"):
            return

        def done(code, text):
            self.profile_status.setText("Defaults restored." if code == 0 else f"Reset failed (exit {code}).")
            if code != 0:
                qt.error(self, "Reset failed", text or "No output")
            self.refresh()

        qt.run_async(tuning.reset, done)

    def edit_custom(self):
        dlg = CustomProfileDialog(self, tuning.profiles().get("Custom"))
        if dlg.exec() == QDialog.DialogCode.Accepted:
            tuning.save_custom(dlg.result_profile())
            self.refresh()
            idx = self.profile_combo.findData("Custom")
            if idx >= 0:
                self.profile_combo.setCurrentIndex(idx)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Aureon Performance Tuner")
    qt.apply_style(app)
    window = PerformanceTuner()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
