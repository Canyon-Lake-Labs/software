# Packaging and architecture

## Modules

| Module | Responsibility |
|---|---|
| `aureonlib.util` | Process execution, paths, privilege selection, JSON, notifications |
| `aureonlib.apt` | python3-apt/apt-cache wrapper, search index, upgrades, history, sources |
| `aureonlib.flatpak` | Remotes, installed/search, install/remove (opt-in Flathub) |
| `aureonlib.system` | `/proc`, `/sys`, `lspci`, `lsblk`, `nmcli`, psutil, services, startup |
| `aureonlib.drivers` | GPU detection, driver state, license text, installation |
| `aureonlib.gaming` | Component matrix, profiles, launchers, Vulkan, Gaming Mode |
| `aureonlib.theme` | Color schemes, wallpapers, accent colors |
| `aureonlib.qt` | Shared stylesheet, async worker, output dialog, header widgets |

## Privilege boundary

Every mutating operation is a call to:

```
pkexec /usr/libexec/aureon-helper <action> [validated args]
```

or `sudo -n` for the live account. The helper accepts only:

`apt-update`, `apt-install`, `apt-remove`, `apt-upgrade`, `apt-full-upgrade`,
`apt-fix`, `apt-autoremove`, `dpkg-configure`, `driver-install`,
`steam-install`, `flatpak-add-flathub`, `flatpak-install`, `flatpak-remove`,
`service-start`, `service-stop`, `service-enable`, `service-disable`.

Package names match `^[a-z0-9][a-z0-9+.-]{1,80}$`; Flatpak IDs match a strict
reverse-DNS pattern; service units come from a fixed set. No shell, no arbitrary
command, no path arguments.

## Threading

Qt work runs on `QThreadPool` via `aureonlib.qt.run_async`. Workers return
`(code, text)`; the UI updates in the signal callback. Long APT operations show a
modal output dialog with the real command output.

## Packaging

`debian/control` defines one source and six binary packages. `debian/rules`
installs source files directly into `debian/<package>/`; there is no compiled
extension. `packages/build-debs.sh` runs `dpkg-buildpackage -b -us -uc -tc -d`.

The APT archive is built by `scripts/publish-repo.sh`, signed with the
`AUREON_GPG_PRIVATE_KEY` secret in CI, and deployed to the `gh-pages` branch.
