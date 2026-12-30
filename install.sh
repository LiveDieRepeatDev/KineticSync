#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${PREFIX:-$HOME/.local}"
PACKAGE_DIR="$PREFIX/share/kineticsync"
BIN_DIR="$PREFIX/bin"

mkdir -p "$PACKAGE_DIR" "$BIN_DIR"
rm -rf "$PACKAGE_DIR/kineticsync"
cp -a "$ROOT/src/kineticsync" "$PACKAGE_DIR/kineticsync"

cat > "$BIN_DIR/kineticsync" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="$PACKAGE_DIR\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m kineticsync "\$@"
EOF
chmod 755 "$BIN_DIR/kineticsync"

if ! python3 -c "import gi" >/dev/null 2>&1; then
  echo "KineticSync needs PyGObject, GTK 4, and libadwaita for the graphical interface." >&2
  echo "On Arch/CachyOS: sudo pacman -S python-gobject gtk4 libadwaita" >&2
  exit 1
fi

if ! command -v gh >/dev/null 2>&1 || ! command -v git >/dev/null 2>&1; then
  echo "KineticSync needs git and the GitHub CLI (gh)." >&2
  echo "On Arch/CachyOS: sudo pacman -S git github-cli" >&2
  exit 1
fi

APPLICATIONS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$APPLICATIONS_DIR"
cat > "$APPLICATIONS_DIR/kineticsync.desktop" <<EOF
[Desktop Entry]
Name=KineticSync
Comment=Sync KineticWE and Noctalia settings across machines
Exec=$BIN_DIR/kineticsync
Icon=folder-sync
Terminal=false
Type=Application
Categories=Utility;Settings;
EOF

echo "Installed KineticSync to $BIN_DIR/kineticsync"
echo "Open it with: kineticsync"
