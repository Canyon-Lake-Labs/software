# Contributing to Aureon Software

Thank you for improving Aureon. This repository contains the applications and
CLI that ship with the distribution.

## Before you start

- Read the [BaseOS contributing guide](https://github.com/Canyon-Lake-Labs/BaseOS/blob/main/CONTRIBUTING.md).
- Read [docs/architecture.md](docs/architecture.md) for the privilege model.
- Search issues and pull requests.
- Security issues: private advisory, not a public issue.

## Development

```bash
python3 -m pytest -q                    # 18 tests, including headless Qt
./packages/build-debs.sh out/           # six .deb packages
```

The target runtime is Debian 13 with `python3-pyside6` 6.8, `python3-apt`, and
`python3-psutil`. Test in the same container as CI:

```bash
docker build -t aureon-software-test -f scripts/Dockerfile.test .
docker run --rm -v "$PWD":/software:ro -w /software \
  -e QT_QPA_PLATFORM=offscreen -e HOME=/tmp aureon-software-test \
  python3 -m pytest -q -p no:cacheprovider
```

## Rules

- **No fake functionality.** Buttons must call real backends. Do not add a
  placeholder that pretends to install, update, or detect something.
- **No arbitrary root execution.** Mutating actions go through
  `cli/aureon-helper` and its validated action whitelist. Never add a
  `run-command` action.
- **No new heavyweight dependencies** without discussion. Prefer stdlib,
  `aureonlib`, and existing Debian packages.
- **Keep the UI coherent.** Use `aureonlib.qt` styles and the Aureon palette.
- **Preserve Debian compatibility.** Do not invent a package manager or fork
  APT/Flatpak.
- **Tests.** Add or update tests for parsing logic and any new window.

## Pull requests

- One logical change.
- Explain what changed and how you tested it (Qt offscreen, container, hardware).
- Update docs for user-visible changes.
- Do not bump versions or edit release notes unless asked.

## Licensing

Code is MIT; artwork and docs are CC BY-SA 4.0. By contributing you confirm you
have the right to license your work this way and that no proprietary code or
assets are included.
