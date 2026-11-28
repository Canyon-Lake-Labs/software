#!/bin/bash
# SPDX-License-Identifier: LicenseRef-CLL-2.0
# Copyright (c) 2026 Canyon Lake Labs
# Build the signed APT repository tree for GitHub Pages.
#   GNUPGHOME=/path/to/gnupg ./scripts/publish-repo.sh out/debs out/repo
set -Eeuo pipefail

DEBS="${1:?usage: publish-repo.sh DEBDIR OUTDIR [suite]}"
OUT="${2:?usage: publish-repo.sh DEBDIR OUTDIR [suite]}"
SUITE="${3:-stable}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION=$(head -1 "$ROOT/VERSION")
CODENAME=$(sed -n '2p' "$ROOT/VERSION")
export GNUPGHOME="${GNUPGHOME:-$HOME/.gnupg}"

KEYID=$(gpg --batch --list-secret-keys --with-colons 2>/dev/null | awk -F: '/^sec:/{print $5; exit}')
[[ -n "$KEYID" ]] || { echo "error: no GPG signing key in $GNUPGHOME" >&2; exit 2; }

shopt -s nullglob
debs=("$DEBS"/*.deb)
((${#debs[@]})) || { echo "error: no .deb files in $DEBS" >&2; exit 2; }

rm -rf "$OUT"
mkdir -p "$OUT/pool/main" "$OUT/dists/$SUITE/main/binary-amd64"
cp "${debs[@]}" "$OUT/pool/main/"
cd "$OUT"

apt-ftparchive packages pool > "dists/$SUITE/main/binary-amd64/Packages"
gzip -9 -k -f "dists/$SUITE/main/binary-amd64/Packages"

cat > /tmp/aureon-release.conf <<EOF
APT::FTPArchive::Release::Origin "Aureon Linux";
APT::FTPArchive::Release::Label "Aureon Linux";
APT::FTPArchive::Release::Suite "$SUITE";
APT::FTPArchive::Release::Codename "$CODENAME";
APT::FTPArchive::Release::Version "$VERSION";
APT::FTPArchive::Release::Architectures "amd64";
APT::FTPArchive::Release::Components "main";
APT::FTPArchive::Release::Description "Aureon Linux $VERSION ($CODENAME) package archive";
EOF
apt-ftparchive -c /tmp/aureon-release.conf release "dists/$SUITE" > "dists/$SUITE/Release"

gpg --batch --yes --armor --detach-sign --output "dists/$SUITE/Release.gpg" "dists/$SUITE/Release"
gpg --batch --yes --clearsign --output "dists/$SUITE/InRelease" "dists/$SUITE/Release"
gpg --batch --yes --export "$KEYID" > aureon-archive-keyring.gpg
gpg --batch --yes --armor --export "$KEYID" > aureon-archive-keyring.asc

cat > index.html <<EOF
<!doctype html>
<meta charset="utf-8">
<title>Aureon Linux package archive</title>
<style>body{background:#0A0F1A;color:#E6EDF3;font:16px system-ui,sans-serif;max-width:760px;margin:80px auto;padding:0 24px}a{color:#1FD1C7}code{color:#E8A33D}</style>
<h1>Aureon Linux package archive</h1>
<p>This is the signed APT repository for <strong>Aureon Linux $VERSION “$CODENAME”</strong>,
published by Canyon Lake Labs.</p>
<pre><code>Types: deb
URIs: https://canyon-lake-labs.github.io/software
Suites: $SUITE
Components: main
Signed-By: /usr/share/keyrings/aureon-archive-keyring.gpg</code></pre>
<p>Key fingerprint: <code>$(gpg --batch --with-colons --fingerprint "$KEYID" | awk -F: '/^fpr:/{print $10; exit}')</code></p>
<p><a href="dists/$SUITE/InRelease">InRelease</a> ·
<a href="dists/$SUITE/Release">Release</a> ·
<a href="aureon-archive-keyring.asc">Public key</a></p>
<p>Aureon is an independent distribution based on Debian and is not an official
Debian, KDE, Valve, Bazzite, or Nobara product.</p>
EOF
touch .nojekyll

echo "Repository built at $OUT"
find "$OUT" -maxdepth 4 -type f | sort | sed "s|$OUT|  |"
