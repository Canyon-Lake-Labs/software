# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Local account management through AccountsService and PolicyKit.

AccountsService owns user creation/removal and the D-Bus policy. This module
never edits /etc/passwd or /etc/shadow, never stores passwords, and never passes
a plaintext password as a command-line argument. Password hashes are produced
through OpenSSL's stdin interface and handed to AccountsService.
"""
from __future__ import annotations

import os
import pwd
import re
import subprocess
from dataclasses import dataclass

USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
ACCOUNT_STANDARD = 0
ACCOUNT_ADMIN = 1


class AccountError(Exception):
    """User-presentable account operation failure."""


@dataclass
class Account:
    path: str
    username: str
    real_name: str
    uid: int
    account_type: int
    automatic_login: bool
    locked: bool
    system: bool
    icon: str = ""

    @property
    def admin(self) -> bool:
        return self.account_type == ACCOUNT_ADMIN

    @property
    def display(self) -> str:
        return self.real_name or self.username


def _dbus():
    try:
        import dbus
    except ImportError as exc:  # pragma: no cover - package dependency failure
        raise AccountError("python3-dbus is not installed; account management is unavailable.") from exc
    try:
        bus = dbus.SystemBus()
        obj = bus.get_object("org.freedesktop.Accounts", "/org/freedesktop/Accounts")
        return dbus, bus, dbus.Interface(obj, "org.freedesktop.Accounts")
    except Exception as exc:
        raise AccountError("AccountsService is not available. Is accountsservice installed and running?") from exc


def available() -> bool:
    try:
        _dbus()
        return True
    except AccountError:
        return False


def _props(bus, dbus, path: str) -> dict:
    obj = bus.get_object("org.freedesktop.Accounts", path)
    iface = dbus.Interface(obj, "org.freedesktop.DBus.Properties")
    return {str(k): v for k, v in iface.GetAll("org.freedesktop.Accounts.User").items()}


def _account(bus, dbus, path: str) -> Account:
    p = _props(bus, dbus, path)
    return Account(
        path=str(path),
        username=str(p.get("UserName", "")),
        real_name=str(p.get("RealName", "")),
        uid=int(p.get("Uid", 0)),
        account_type=int(p.get("AccountType", ACCOUNT_STANDARD)),
        automatic_login=bool(p.get("AutomaticLogin", False)),
        locked=bool(p.get("Locked", False)),
        system=bool(p.get("SystemAccount", False)),
        icon=str(p.get("IconFile", "")),
    )


def accounts() -> list[Account]:
    dbus, bus, iface = _dbus()
    result = []
    try:
        paths = iface.ListCachedUsers(timeout=15)
    except Exception as exc:
        raise AccountError(f"Could not list local accounts: {exc}") from exc
    for path in paths:
        try:
            item = _account(bus, dbus, path)
        except Exception:
            continue
        if not item.system and item.username:
            result.append(item)
    return sorted(result, key=lambda a: (not a.admin, a.username))


def current_username() -> str:
    try:
        return pwd.getpwuid(os.getuid()).pw_name
    except KeyError:
        return os.environ.get("USER", "")


def _validate_username(username: str) -> str:
    username = username.strip()
    if not USER_RE.match(username):
        raise AccountError("Username must start with a letter or underscore and contain only lowercase letters, digits, _ and -.")
    if username in ("root", "nobody", current_username()):
        raise AccountError("That username is reserved or already in use.")
    try:
        pwd.getpwnam(username)
    except KeyError:
        return username
    raise AccountError("That username already exists.")


def _validate_name(name: str) -> str:
    name = name.strip()
    if not name or len(name) > 80 or CONTROL_RE.search(name):
        raise AccountError("Display name must be 1-80 characters without control characters.")
    return name


def _validate_password(password: str) -> str:
    if len(password) < 8:
        raise AccountError("Password must be at least 8 characters.")
    if len(password) > 1024 or "\x00" in password:
        raise AccountError("Password is not valid.")
    return password


def _password_hash(password: str) -> str:
    """SHA-512 crypt hash without exposing the password in argv."""
    try:
        proc = subprocess.run(["openssl", "passwd", "-6", "-stdin"], input=password,
                              capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AccountError(f"Could not hash the password: {exc}") from exc
    value = proc.stdout.strip()
    if proc.returncode != 0 or not value.startswith("$6$"):
        raise AccountError("OpenSSL could not produce a password hash.")
    return value


def _user_iface(bus, dbus, path: str):
    obj = bus.get_object("org.freedesktop.Accounts", path)
    return dbus.Interface(obj, "org.freedesktop.Accounts.User")


def create(username: str, real_name: str, password: str, admin: bool = False) -> Account:
    username = _validate_username(username)
    real_name = _validate_name(real_name)
    password = _validate_password(password)
    dbus, bus, iface = _dbus()
    try:
        path = iface.CreateUser(dbus.String(username), dbus.String(real_name),
                                dbus.Int32(ACCOUNT_ADMIN if admin else ACCOUNT_STANDARD), timeout=60)
        iface_user = _user_iface(bus, dbus, str(path))
        iface_user.SetPassword(dbus.String(_password_hash(password)), dbus.String(""), timeout=60)
        iface_user.SetRealName(dbus.String(real_name), timeout=30)
        iface_user.SetAccountType(dbus.Int32(ACCOUNT_ADMIN if admin else ACCOUNT_STANDARD), timeout=30)
        return _account(bus, dbus, str(path))
    except AccountError:
        raise
    except Exception as exc:
        raise AccountError(f"Could not create the account: {exc}") from exc


def set_password(path: str, password: str) -> None:
    password = _validate_password(password)
    dbus, bus, _ = _dbus()
    try:
        _user_iface(bus, dbus, path).SetPassword(dbus.String(_password_hash(password)), dbus.String(""), timeout=60)
    except Exception as exc:
        raise AccountError(f"Could not change the password: {exc}") from exc


def set_real_name(path: str, real_name: str) -> None:
    real_name = _validate_name(real_name)
    dbus, bus, _ = _dbus()
    try:
        _user_iface(bus, dbus, path).SetRealName(dbus.String(real_name), timeout=30)
    except Exception as exc:
        raise AccountError(f"Could not change the display name: {exc}") from exc


def set_admin(path: str, admin: bool) -> None:
    dbus, bus, _ = _dbus()
    try:
        _user_iface(bus, dbus, path).SetAccountType(
            dbus.Int32(ACCOUNT_ADMIN if admin else ACCOUNT_STANDARD), timeout=30)
    except Exception as exc:
        raise AccountError(f"Could not change the account type: {exc}") from exc


def set_automatic_login(path: str, enabled: bool) -> None:
    dbus, bus, _ = _dbus()
    try:
        _user_iface(bus, dbus, path).SetAutomaticLogin(dbus.Boolean(enabled), timeout=30)
    except Exception as exc:
        raise AccountError(f"Could not change automatic login: {exc}") from exc


def remove(path: str, remove_files: bool = False) -> None:
    dbus, bus, iface = _dbus()
    try:
        item = _account(bus, dbus, path)
        if item.username == current_username():
            raise AccountError("You cannot delete the account you are signed in as.")
        if item.username == "root":
            raise AccountError("The root account cannot be deleted.")
        iface.DeleteUser(dbus.UInt64(item.uid), dbus.Boolean(remove_files), timeout=60)
    except AccountError:
        raise
    except Exception as exc:
        raise AccountError(f"Could not delete the account: {exc}") from exc
