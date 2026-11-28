# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
"""User-data backup and restore built on tar/zstd.

Backups are ordinary .tar.zst archives owned by the user. No daemon, cloud
service, or hidden copy is created. Restoration is explicit and never writes
outside the chosen destination.
"""
from __future__ import annotations

import datetime as dt
import os
from dataclasses import dataclass
from pathlib import Path

from . import util


@dataclass
class BackupArchive:
    path: str
    size: int
    modified: str


def default_destination() -> Path:
    p = Path.home() / "Aureon Backups"
    p.mkdir(parents=True, exist_ok=True)
    return p


def list_archives(destination: str | None = None) -> list[BackupArchive]:
    root = Path(destination).expanduser() if destination else default_destination()
    if not root.exists():
        return []
    out = []
    for p in sorted(root.glob("aureon-backup-*.tar.zst"), reverse=True):
        try:
            st = p.stat()
            out.append(BackupArchive(str(p), st.st_size,
                                     dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")))
        except OSError:
            pass
    return out


def estimate(sources: list[str]) -> int:
    total = 0
    for src in sources:
        p = Path(src).expanduser()
        if p.is_file():
            total += p.stat().st_size if p.exists() else 0
        elif p.is_dir():
            for root, _, files in os.walk(p):
                for name in files:
                    try:
                        fp = Path(root) / name
                        if not fp.is_symlink():
                            total += fp.stat().st_size
                    except OSError:
                        pass
    return total


def create(sources: list[str], destination: str | None = None,
           label: str = "") -> tuple[int, str]:
    if not sources:
        return 2, "Select at least one folder to back up."
    root = Path(destination).expanduser() if destination else default_destination()
    root.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in label)[:40].strip("-")
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = root / f"aureon-backup-{stamp}{('-' + safe) if safe else ''}.tar.zst"
    if out.exists():
        return 2, f"Archive already exists: {out}"
    # Build a NUL-separated file list so unusual names are handled safely.
    listfile = root / f".aureon-backup-{stamp}.list"
    try:
        with listfile.open("wb") as fh:
            for src in sources:
                p = Path(src).expanduser().resolve()
                if not p.exists():
                    return 2, f"Source does not exist: {p}"
                if p == Path("/"):
                    return 2, "Refusing to archive the entire filesystem."
                fh.write(str(p).encode() + b"\0")
        # The default destination lives inside the home folder, so keep the
        # archive being written (and the temp list) out of its own contents.
        skip = [str(out.resolve()).lstrip("/"), str(listfile.resolve()).lstrip("/")]
        code, stdout, stderr = util.run(
            ["tar", "--zstd", "-C", "/", "--null", *(f"--exclude={s}" for s in skip),
             "-cf", str(out), "--files-from", str(listfile)],
            timeout=0)
        if code != 0:
            out.unlink(missing_ok=True)  # never leave a truncated archive behind
        return code, (stdout + stderr).strip() or f"Created {out}"
    except Exception as exc:
        return 1, str(exc)
    finally:
        listfile.unlink(missing_ok=True)


def verify(archive: str) -> tuple[int, str]:
    code, out, err = util.run(["tar", "--zstd", "-tf", archive], timeout=600)
    lines = out.count("\n")
    return code, (f"Archive is readable: {lines} entries." if code == 0 else (out + err).strip())


def restore(archive: str, destination: str) -> tuple[int, str]:
    a = Path(archive).expanduser()
    d = Path(destination).expanduser()
    if not a.exists():
        return 2, "Archive not found."
    if str(d.resolve()) == "/":
        return 2, "Refusing to restore directly into the filesystem root."
    d.mkdir(parents=True, exist_ok=True)
    code, out, err = util.run(["tar", "--zstd", "-xf", str(a), "-C", str(d)], timeout=0)
    return code, (out + err).strip() or f"Restored into {d}"
