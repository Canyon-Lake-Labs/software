# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""Aureon Linux shared system library.

Used by the aureon CLI and every Aureon desktop application.  The library is
deliberately dependency-light: python3-apt and python3-psutil are the only
non-stdlib requirements, and both are present on every Aureon install.
"""
from __future__ import annotations

__version__ = "1.3.1~beta1"
__codename__ = "Delfino"

DISTRO_NAME = "Aureon Linux"
DISTRO_VERSION = "1.3.1"
DISTRO_DISPLAY = "1.3.1-beta1"
DISTRO_CODENAME = "Delfino"
PUBLISHER = "Canyon Lake Labs"
HOMEPAGE = "https://canyonlakelabs.com/aureon"
SUPPORT_URL = "https://github.com/Canyon-Lake-Labs/Aureon-Linux/issues"
DOCS_URL = "https://github.com/Canyon-Lake-Labs/Aureon-Linux/tree/main/docs"

ACCENT = "#38E1FF"
GOLD = "#F0C674"
MIST = "#E6EDF3"
SLATE = "#8FA3B8"
