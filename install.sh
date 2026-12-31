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

if ! python3 -c "import PySide6" >/dev/null 2>&1; then
  echo "KineticSync needs PySide6 for the graphical interface." >&2
  echo "On Arch/CachyOS: sudo pacman -S pyside6" >&2
  exit 1
fi

if ! command -v gh >/dev/null 2>&1 || ! command -v git >/dev/null 2>&1; then
  echo "KineticSync needs git and the GitHub CLI (gh)." >&2
  echo "On Arch/CachyOS: sudo pacman -S git github-cli" >&2
  exit 1
fi

DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
ICON_ROOT="$DATA_HOME/icons/hicolor"
for size in 16 22 24 32 48 64 128 256 512; do
  install -Dm644 "$ROOT/packaging/icons/hicolor/${size}x${size}/apps/kineticsync.png" \
    "$ICON_ROOT/${size}x${size}/apps/kineticsync.png"
done
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "$ICON_ROOT" >/dev/null 2>&1 || true
fi

APPLICATIONS_DIR="$DATA_HOME/applications"
mkdir -p "$APPLICATIONS_DIR"
cat > "$APPLICATIONS_DIR/kineticsync.desktop" <<EOF
[Desktop Entry]
Name=KineticSync
Comment=Sync KineticWE and Noctalia settings across machines
Exec=$BIN_DIR/kineticsync
Icon=kineticsync
Terminal=false
Type=Application
Categories=Utility;Settings;
EOF

AUTOSTART_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
mkdir -p "$AUTOSTART_DIR"
cat > "$AUTOSTART_DIR/kineticsync-applet.desktop" <<EOF
[Desktop Entry]
Name=KineticSync
Comment=Pause or enable KineticSync automatic syncing
Exec=$BIN_DIR/kineticsync applet
Icon=kineticsync
Terminal=false
Type=Application
Categories=Utility;
X-GNOME-Autostart-enabled=true
NoDisplay=true
EOF

if ! pgrep -f "[k]ineticsync applet" >/dev/null 2>&1; then
  setsid "$BIN_DIR/kineticsync" applet >/dev/null 2>&1 < /dev/null &
fi

echo "Installed KineticSync to $BIN_DIR/kineticsync"
echo "Open it with: kineticsync"
echo "Right-click the tray icon to pause or enable automatic sync."
