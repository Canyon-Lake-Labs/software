"""Validation tests for Aureon Accounts. D-Bus mutations are not exercised."""
import pytest

from aureonlib import accounts


def test_username_validation():
    assert accounts._validate_username("aureon") == "aureon"
    for bad in ("Root", "root", "-bad", "with space", "UPPER", "a" * 40):
        with pytest.raises(accounts.AccountError):
            accounts._validate_username(bad)


def test_display_name_validation():
    assert accounts._validate_name("  Ada Lovelace  ") == "Ada Lovelace"
    for bad in ("", "line\nbreak", "x" * 81):
        with pytest.raises(accounts.AccountError):
            accounts._validate_name(bad)


def test_password_validation():
    assert accounts._validate_password("correct horse") == "correct horse"
    for bad in ("short", "", "x" * 1025):
        with pytest.raises(accounts.AccountError):
            accounts._validate_password(bad)


def test_password_hash_is_not_plaintext():
    value = accounts._password_hash("correct horse battery")
    assert value.startswith("$6$")
    assert "correct horse" not in value


def test_accounts_window_constructs(qapp, monkeypatch):
    """The window must build without the old signal/attribute collision."""
    import importlib.util
    from pathlib import Path
    monkeypatch.setattr(accounts, "accounts", lambda: [])
    path = Path(__file__).resolve().parents[1] / "applications/accounts/accounts.py"
    spec = importlib.util.spec_from_file_location("aureon_accounts_app", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    win = mod.AccountsWindow()
    assert win.windowTitle() == "Aureon Accounts"
    win.close()
