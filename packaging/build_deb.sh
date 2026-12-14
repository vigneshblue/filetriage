#!/usr/bin/env bash
# Builds a Debian/Ubuntu package (pure Python, architecture "all") from the source tree.
# Usage: packaging/build_deb.sh [OUTPUT_DIR]      -> OUTPUT_DIR/filetriage_<version>_all.deb
# It uses the system's Python, GTK and WebKitGTK (listed as dependencies), so it is tiny next to the PyInstaller build.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-$ROOT/dist}
VERSION=$(python3 -c "import sys; sys.path.insert(0, '$ROOT'); from filetriage import __version__; print(__version__)")
PKG=$(mktemp -d)
trap 'rm -rf "$PKG"' EXIT

install -d "$PKG/usr/lib/filetriage" "$PKG/usr/bin" "$PKG/usr/share/applications" \
  "$PKG/usr/share/icons/hicolor/scalable/apps" "$PKG/usr/share/icons/hicolor/256x256/apps" \
  "$PKG/usr/share/doc/filetriage" "$PKG/DEBIAN"

cp -r "$ROOT/filetriage" "$PKG/usr/lib/filetriage/filetriage"
find "$PKG/usr/lib/filetriage" -name __pycache__ -prune -exec rm -rf {} +
find "$PKG/usr/lib/filetriage" -type d -exec chmod 755 {} + ; find "$PKG/usr/lib/filetriage" -type f -exec chmod 644 {} +

cat > "$PKG/usr/bin/filetriage" <<'EOS'
#!/bin/sh
PYTHONPATH=/usr/lib/filetriage${PYTHONPATH:+:$PYTHONPATH} exec /usr/bin/python3 -m filetriage "$@"
EOS
chmod 755 "$PKG/usr/bin/filetriage"

cat > "$PKG/usr/share/applications/filetriage.desktop" <<'EOS'
[Desktop Entry]
Type=Application
Name=FileTriage
GenericName=File Triage
Comment=Go through a messy folder: see every file, decide, clear the clutter
Exec=filetriage %f
Icon=filetriage
Terminal=false
Categories=System;FileTools;FileManager;
Keywords=files;folder;declutter;preview;triage;
StartupWMClass=filetriage
EOS
install -m 644 "$ROOT/packaging/icon.svg" "$PKG/usr/share/icons/hicolor/scalable/apps/filetriage.svg"
install -m 644 "$ROOT/filetriage/ui/icon.png" "$PKG/usr/share/icons/hicolor/256x256/apps/filetriage.png"

{ echo "Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/"
  echo "Upstream-Name: FileTriage"; echo "Source: https://github.com/vigneshblue/filetriage"; echo
  echo "Files: *"; echo "Copyright: FileTriage contributors"; echo "License: MIT"
  sed 's/^$/./; s/^/ /' "$ROOT/LICENSE"; } > "$PKG/usr/share/doc/filetriage/copyright"
printf 'filetriage (%s) stable; urgency=low\n\n  * See https://github.com/vigneshblue/filetriage/releases\n\n -- FileTriage <vigneshblue@users.noreply.github.com>  %s\n' \
  "$VERSION" "$(date -R)" | gzip -9n > "$PKG/usr/share/doc/filetriage/changelog.gz"

SIZE=$(du -sk --exclude=DEBIAN "$PKG" | cut -f1)
cat > "$PKG/DEBIAN/control" <<EOS
Package: filetriage
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Installed-Size: $SIZE
Depends: python3 (>= 3.9), python3-gi, gir1.2-gtk-3.0, gir1.2-webkit2-4.1, python3-webview
Maintainer: FileTriage <vigneshblue@users.noreply.github.com>
Homepage: https://vigneshblue.github.io/filetriage/
Description: go through a messy folder and clear the clutter
 See every file with an instant preview (text, code, web pages, images,
 PDFs, audio, video), decide whether it is needed, then rename it, move it
 to another folder or delete it with the arrow keys. Deleting goes to the
 system Trash and can be undone. Runs entirely on your computer.
EOS

chmod 755 "$PKG"; chmod -R go-w "$PKG"
mkdir -p "$OUT"
dpkg-deb --root-owner-group -Zxz --build "$PKG" "$OUT/filetriage_${VERSION}_all.deb" >/dev/null
echo "$OUT/filetriage_${VERSION}_all.deb"
