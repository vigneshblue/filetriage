#!/usr/bin/env bash
# Builds a signed apt repository from a folder of .deb files.
# Usage: packaging/build_apt_repo.sh DEB_DIR OUT_DIR      (the signing key must be in the current gpg keyring)
# Result: OUT_DIR/{pool,dists/stable,filetriage.gpg,filetriage.asc}. Users add it as described on the website.
set -euo pipefail
DEBS=$1; OUT=$2
KEY=${APT_SIGNING_KEY:-$(gpg --list-secret-keys --with-colons | awk -F: '/^sec/{print $5; exit}')}
[ -n "$KEY" ] || { echo "no signing key" >&2; exit 1; }
mkdir -p "$OUT/pool/main"; cp "$DEBS"/*.deb "$OUT/pool/main/"
cd "$OUT"
ARCHES="amd64 arm64 all"   # the package is architecture-independent; every index lists it
for a in $ARCHES; do mkdir -p "dists/stable/main/binary-$a"; done
apt-ftparchive packages pool > Packages.tmp
for a in $ARCHES; do cp Packages.tmp "dists/stable/main/binary-$a/Packages"; gzip -9kn "dists/stable/main/binary-$a/Packages"; done
rm Packages.tmp
apt-ftparchive -o APT::FTPArchive::Release::Origin=FileTriage -o APT::FTPArchive::Release::Label=FileTriage \
  -o APT::FTPArchive::Release::Suite=stable -o APT::FTPArchive::Release::Codename=stable \
  -o APT::FTPArchive::Release::Architectures="$ARCHES" -o APT::FTPArchive::Release::Components=main \
  release dists/stable > dists/stable/Release
gpg --batch --yes --default-key "$KEY" --clearsign -o dists/stable/InRelease dists/stable/Release
gpg --batch --yes --default-key "$KEY" -abs -o dists/stable/Release.gpg dists/stable/Release
gpg --export "$KEY" > filetriage.gpg
gpg --armor --export "$KEY" > filetriage.asc
