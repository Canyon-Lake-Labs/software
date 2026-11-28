# Optional themes

The distribution's default Plasma look-and-feel, color schemes, SDDM theme, and
wallpapers live in the BaseOS repository under `config/kde/` and
`config/branding/`.

This directory is for **optional** add-ons maintained alongside the applications:
additional color schemes, icon overrides, and accent packs. Anything installed by
default must also exist in BaseOS so the ISO build does not depend on this
repository for core branding.

Current extras:

- None yet. Aureon Dark and Aureon Light ship with the OS.

To propose a theme, open a pull request with:

- A `.colors` file or a Plasma look-and-feel package.
- A preview image.
- License and attribution (CC BY-SA 4.0 or a compatible license).
- A statement that it does not depend on unmaintained third-party themes.
