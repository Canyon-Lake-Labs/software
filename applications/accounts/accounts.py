#!/usr/bin/python3
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Aureon Accounts — local users through AccountsService and PolicyKit."""
from __future__ import annotations

import sys

sys.path.insert(0, "/usr/lib/python3/dist-packages")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QPushButton, QVBoxLayout,
                               QWidget)

from aureonlib import accounts, qt


class NewAccountDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Create account")
        self.setMinimumWidth(430)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.username = QLineEdit()
        self.username.setPlaceholderText("lowercase username")
        self.real_name = QLineEdit()
        self.real_name.setPlaceholderText("Display name")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("At least 8 characters")
        self.confirm = QLineEdit()
        self.confirm.setEchoMode(QLineEdit.EchoMode.Password)
        self.admin = QCheckBox("Administrator")
        form.addRow("Username", self.username)
        form.addRow("Display name", self.real_name)
        form.addRow("Password", self.password)
        form.addRow("Confirm password", self.confirm)
        form.addRow("", self.admin)
        layout.addLayout(form)
        note = qt.label("AccountsService will ask for authorization through PolicyKit. "
                        "The password is hashed locally and is never written to a log.", "Muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel
                                   | QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def accept(self):
        if self.password.text() != self.confirm.text():
            qt.error(self, "Passwords do not match", "Enter the same password twice.")
            return
        try:
            accounts._validate_username(self.username.text())
            accounts._validate_name(self.real_name.text())
            accounts._validate_password(self.password.text())
        except accounts.AccountError as exc:
            qt.error(self, "Cannot create account", str(exc))
            return
        super().accept()


class PasswordDialog(QDialog):
    def __init__(self, parent=None, username=""):
        super().__init__(parent)
        self.setWindowTitle(f"Change password — {username}")
        self.setMinimumWidth(400)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirm = QLineEdit()
        self.confirm.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("New password", self.password)
        form.addRow("Confirm password", self.confirm)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel
                                   | QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def accept(self):
        if self.password.text() != self.confirm.text():
            qt.error(self, "Passwords do not match", "Enter the same password twice.")
            return
        try:
            accounts._validate_password(self.password.text())
        except accounts.AccountError as exc:
            qt.error(self, "Cannot set password", str(exc))
            return
        super().accept()


class AccountsWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Aureon Accounts")
        self.resize(980, 650)
        self.current: accounts.Account | None = None
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(qt.header("Accounts", "Local users, administrators, and sign-in settings"))
        body = QWidget()
        outer.addWidget(body, 1)
        row = QHBoxLayout(body)
        row.setContentsMargins(24, 18, 24, 24)
        self.list = QListWidget()
        self.list.setFixedWidth(300)
        self.list.currentItemChanged.connect(self.selected)
        row.addWidget(self.list)
        side = QVBoxLayout()
        row.addLayout(side, 1)
        self.title = qt.label("", "Title")
        side.addWidget(self.title)
        self.detail = qt.label("", "Muted")
        self.detail.setWordWrap(True)
        side.addWidget(self.detail)
        self.type_label = qt.label("", "")
        side.addWidget(self.type_label)
        self.auto = QCheckBox("Automatically sign in to this account")
        self.auto.toggled.connect(self.auto_changed)
        side.addWidget(self.auto)
        side.addSpacing(12)
        new = qt.button("Create account", primary=True)
        new.clicked.connect(self.create)
        self.password = qt.button("Change password")
        self.password.clicked.connect(self.change_password)
        self.rename = qt.button("Change display name")
        self.rename.clicked.connect(self.rename_account)
        self.admin_btn = qt.button("Make administrator")
        self.admin_btn.clicked.connect(self.toggle_admin)
        self.delete = qt.button("Delete account", danger=True)
        self.delete.clicked.connect(self.delete_account)
        for b in (new, self.password, self.rename, self.admin_btn, self.delete):
            side.addWidget(b)
        side.addStretch(1)
        self.status = qt.label("", "Muted")
        self.status.setWordWrap(True)
        side.addWidget(self.status)
        self.refresh()

    def refresh(self):
        self.list.blockSignals(True)
        self.list.clear()
        try:
            items = accounts.accounts()
        except accounts.AccountError as exc:
            self.status.setText(str(exc))
            items = []
        for a in items:
            label = f"{a.display}  ({a.username})" + ("  · admin" if a.admin else "")
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, a.path)
            self.list.addItem(item)
        self.list.blockSignals(False)
        if self.list.count():
            self.list.setCurrentRow(0)
        else:
            self.current = None
            self.title.setText("No local accounts")
            self.detail.setText("AccountsService did not report any regular users.")
        self.auto.blockSignals(True)
        self.auto.setChecked(False)
        self.auto.blockSignals(False)
        self._enabled(False)

    def _enabled(self, yes: bool):
        for b in (self.password, self.rename, self.admin_btn, self.delete, self.auto):
            b.setEnabled(yes)

    def selected(self, item, _prev=None):
        if not item:
            return
        path = item.data(Qt.ItemDataRole.UserRole)
        # Find the real object without trusting the label.
        try:
            self.current = next((a for a in accounts.accounts() if a.path == path), None)
        except accounts.AccountError as exc:
            self.status.setText(str(exc))
            self.current = None
        if not self.current:
            self._enabled(False)
            return
        a = self.current
        self.title.setText(a.display)
        self.detail.setText(f"Username: {a.username}\nUser ID: {a.uid}\n"
                            f"Account type: {'Administrator' if a.admin else 'Standard user'}"
                            + ("\nAccount is locked" if a.locked else ""))
        self.type_label.setText("Administrator" if a.admin else "Standard user")
        self.admin_btn.setText("Make standard user" if a.admin else "Make administrator")
        self.auto.blockSignals(True)
        self.auto.setChecked(a.automatic_login)
        self.auto.blockSignals(False)
        self._enabled(True)
        self.delete.setEnabled(a.username != accounts.current_username())

    def _async(self, title, fn, done=None):
        dialog = qt.OutputDialog(self, title)
        dialog.close_btn.setEnabled(False)

        def work():
            try:
                result = fn()
                return 0, str(result) if result is not None else "Done."
            except accounts.AccountError as exc:
                return 1, str(exc)
            except Exception as exc:
                return 1, str(exc)

        def finished(code, text):
            dialog.done_with(code, text)
            if done:
                done(code)
            self.refresh()

        qt.run_async(work, finished)
        dialog.exec()

    def create(self):
        dlg = NewAccountDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self._async("Creating account", lambda: accounts.create(
            dlg.username.text(), dlg.real_name.text(), dlg.password.text(), dlg.admin.isChecked()))

    def change_password(self):
        if not self.current:
            return
        dlg = PasswordDialog(self, self.current.username)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self._async("Changing password", lambda: accounts.set_password(
            self.current.path, dlg.password.text()))

    def rename_account(self):
        if not self.current:
            return
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "Display name", "Display name:",
                                        text=self.current.display)
        if not ok:
            return
        self._async("Changing display name", lambda: accounts.set_real_name(self.current.path, name))

    def toggle_admin(self):
        if not self.current:
            return
        target = not self.current.admin
        if not qt.confirm(self, "Change account type",
                          f"Make {self.current.display} {'an administrator' if target else 'a standard user'}?"):
            return
        self._async("Changing account type", lambda: accounts.set_admin(self.current.path, target))

    def auto_changed(self, checked):
        if not self.current:
            return
        if checked and not qt.confirm(self, "Automatic sign-in",
                                      "Automatic sign-in means anyone who powers on this computer can use this account. Enable it?"):
            self.auto.blockSignals(True)
            self.auto.setChecked(False)
            self.auto.blockSignals(False)
            return
        self._async("Changing automatic sign-in",
                    lambda: accounts.set_automatic_login(self.current.path, checked))

    def delete_account(self):
        if not self.current:
            return
        if not qt.confirm(self, "Delete account",
                          f"Delete {self.current.username}?\n\n"
                          "The home directory is kept by default; remove it separately only after "
                          "you have backed up its files."):
            return
        self._async("Deleting account", lambda: accounts.remove(self.current.path, False))


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Aureon Accounts")
    qt.apply_style(app)
    win = AccountsWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
