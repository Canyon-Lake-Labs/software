# Security policy

Report vulnerabilities privately through GitHub Security Advisories:

<https://github.com/Canyon-Lake-Labs/software/security/advisories/new>

Or email `security@canyonlakelabs.com`.

## High-value areas

- `/usr/libexec/aureon-helper` — argument validation, action whitelist, and
  privilege boundary.
- Polkit policy `org.canyonlakelabs.aureon.helper`.
- Any path where user input reaches a subprocess.
- Package/Flatpak ID handling.
- The repository publishing and signing scripts.

## Expectations

Acknowledgement within 7 days, assessment within 14 days, coordinated disclosure,
and credit unless you prefer otherwise.

Do not open a public issue for a vulnerability. Do not include real credentials
or personal data in reports.
