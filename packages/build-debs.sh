#!/bin/bash
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
# Build all Aureon .deb packages. Safe to run as an unprivileged user.
#   ./packages/build-debs.sh [OUTPUT_DIR]
set -Eeuo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
OUT="${1:-$ROOT/out}"

mkdir -p "$OUT"
cd "$ROOT"

if ! command -v dpkg-buildpackage >/dev/null 2>&1; then
    echo "error: dpkg-buildpackage is required (install dpkg-dev and debhelper)" >&2
    exit 2
fi

export DEB_BUILD_OPTIONS="nocheck"
dpkg-buildpackage -b -us -uc -tc -d

shopt -s nullglob
built=(../aureon-tools_*.deb ../aureon-welcome_*.deb ../aureon-software-center_*.deb
       ../aureon-system-manager_*.deb ../aureon-update-manager_*.deb
       ../aureon-gaming-center_*.deb ../aureon-control-center_*.deb
       ../aureon-laptop-manager_*.deb ../aureon-hardware-center_*.deb ../aureon-driver-fetcher_*.deb
       ../aureon-performance-tuner_*.deb ../aureon-network-manager_*.deb
       ../aureon-backup_*.deb ../aureon-recovery_*.deb
       ../aureon-system-cleaner_*.deb ../aureon-terminal_*.deb
       ../aureon-theme-manager_*.deb ../aureon-themes_*.deb ../aureon-accounts_*.deb)
((${#built[@]})) || { echo "error: no packages were produced" >&2; exit 1; }
cp "${built[@]}" "$OUT/"
echo "==> Packages written to $OUT"
ls -1 "$OUT"/*.deb
