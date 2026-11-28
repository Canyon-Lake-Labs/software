"""Headless smoke tests for every Aureon Qt application.

These instantiate the real windows with the offscreen Qt platform. They catch
import errors, broken signal connections, and missing resources without needing
a display server.
"""
import pytest

pytest.importorskip("PySide6")


def test_welcome_window(qapp):
    import welcome
    win = welcome.WelcomeWindow(force=True)
    assert win.windowTitle() == "Aureon Welcome Center"
    assert win.nav.count() == 8
    win.close()


def test_software_center(qapp):
    import software
    win = software.SoftwareCenter()
    assert win.windowTitle() == "Aureon Software Center"
    assert win.tabs.count() == 2
    win.close()


def test_system_manager(qapp):
    import system_manager
    win = system_manager.SystemManager()
    assert win.tabs.count() == 6
    win.close()


def test_update_manager(qapp):
    import update_manager
    win = update_manager.UpdateManager()
    assert win.tabs.count() == 5
    win.close()


def test_gaming_center(qapp):
    import gaming_center
    win = gaming_center.GamingCenter()
    assert win.tabs.count() == 5
    win.close()


def test_control_center(qapp):
    import control_center
    win = control_center.ControlCenter()
    assert win.windowTitle() == "Aureon Control Center"
    win.close()


def test_laptop_manager(qapp):
    import laptop_manager
    win = laptop_manager.LaptopManager()
    assert win.windowTitle() == "Aureon Laptop Manager"
    assert win.tabs.count() == 5
    win.close()


def test_hardware_center(qapp):
    import hardware_center
    win = hardware_center.HardwareCenter()
    assert win.windowTitle() == "Aureon Hardware Center"
    assert win.tabs.count() == 5
    win.close()


def test_performance_tuner(qapp):
    import performance_tuner
    win = performance_tuner.PerformanceTuner()
    assert win.windowTitle() == "Aureon Performance Tuner"
    assert win.tabs.count() == 4
    win.close()


def test_network_manager(qapp):
    import network_manager
    win = network_manager.NetworkManager()
    assert win.windowTitle() == "Aureon Network Manager"
    win.close()


def test_backup_window(qapp):
    import backup
    win = backup.BackupApp()
    assert win.windowTitle() == "Aureon Backup"
    win.close()


def test_recovery_window(qapp):
    import recovery
    win = recovery.RecoveryApp()
    assert win.windowTitle() == "Aureon Recovery"
    win.close()


def test_cleaner_window(qapp):
    import system_cleaner
    win = system_cleaner.CleanerApp()
    assert win.windowTitle() == "Aureon System Cleaner"
    win.close()
