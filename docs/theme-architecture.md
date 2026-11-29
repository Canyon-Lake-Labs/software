# Theme architecture (Delfino)

**Catalog** (`Aureon-Linux/config/aureon/themes`, packaged as `aureon-themes`, installed to
`/usr/share/aureon/themes`): 8 themes described by `theme.json` (see the catalog README).
**Backend** `aureonlib/themes.py`; **GUI** `aureon-theme-manager` (PySide6). Everything runs in
user scope. No privileged helper call is made; nothing here needs root.

## Apply flow

1. Preflight: graphical session, required tools and plasmoids, running plasmashell. Any miss
   fails before anything is changed.
2. Capture a snapshot (kdeglobals, kwinrc, plasmarc, kcminputrc keys; panel layout file).
3. Install assets to `~/.local/share` (colour schemes, sounds, start icons, wallpaper,
   and a complete Plasma style built from the installed Breeze artwork plus the theme colours).
4. Apply with `plasma-apply-colorscheme`, `-desktoptheme`, `-cursortheme`, icon changer,
   `kwriteconfig6` (sounds, cursor size, behaviour, window decoration), then the panel layout via
   plasmashell scripting over D-Bus, then `plasma-apply-wallpaperimage`.
5. On any failed step the snapshot is restored and the result is reported as failed.
6. Success writes `~/.config/aureon/theme.json`.

Every external command goes through one wrapper; user input never reaches a shell. Each step's
real output is shown in the GUI.

## Verification records

The catalog may include an optional `verification` object: `live-tested`,
`partial` or `untested`, with a test date, environment, tested variants and
notes. The Theme Manager shows the state as a badge and `--list --json`
includes a summary. Imported user themes cannot certify themselves. A theme
with only assets is not labelled live-tested.

The shipped beta screenshots are real QEMU captures at 1280x800; generated
illustrations remain under `preview_svg` and are not used as the primary
preview.

## Restore / reset / import / export

Restore previous reapplies the newest snapshot (the last 10 are kept); layout restore restarts
plasmashell. Reset applies the default theme (7). Import accepts a zip with one top-level folder
named after the theme id; it rejects absolute or `..` paths, symlinks, disallowed file types,
more than 600 files or 80 MB, invalid manifests, and built-in ids.

## Plasma 6 limitations

- The panel layout script rebuilds panels; existing panels are replaced, not merged.
- Restoring a layout needs a plasmashell restart (brief panel flicker).
- Cursor and icon changes apply live to most, not all, running apps; X11 vs Wayland differ.
- Sound themes affect new events only.
- Window decoration, blur and floating-panel keys can vary by Plasma version; failures are
  reported, not hidden.
- Themes are inspired by those eras' layouts only; they are not copies of any other OS.
- Verified by automated tests with mocked KDE tools, then exercised in a QEMU live Plasma
  session (Aero and Luna applied, panel layout replaced and selection persisted). Physical
  hardware remains unverified.
