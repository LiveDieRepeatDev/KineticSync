# Maintainer: LiveDieRepeatDev
pkgname=kineticsync
pkgver=1.0.7
pkgrel=1
pkgdesc="Sync KineticWE and Noctalia settings across machines with GitHub"
arch=('any')
url="https://github.com/LiveDieRepeatDev/KineticSync"
license=('MIT')
depends=('python' 'pyside6' 'git' 'github-cli')
makedepends=('python-build' 'python-installer' 'python-setuptools' 'python-wheel')
optdepends=('libnotify: desktop notifications for automatic sync conflicts')
source=("$pkgname-$pkgver.tar.gz::$url/archive/v$pkgver.tar.gz")
sha256sums=('SKIP')

build() {
  cd "KineticSync-$pkgver"
  python -m build --wheel --no-isolation
}

package() {
  cd "KineticSync-$pkgver"
  python -m installer --destdir="$pkgdir" dist/*.whl
  install -Dm644 LICENSE "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
  install -Dm644 packaging/kineticsync.desktop \
    "$pkgdir/usr/share/applications/kineticsync.desktop"
  install -Dm644 packaging/kineticsync-applet.desktop \
    "$pkgdir/etc/xdg/autostart/kineticsync-applet.desktop"
  install -Dm644 packaging/kineticsync-applet.service \
    "$pkgdir/usr/lib/systemd/user/kineticsync-applet.service"
  for size in 16 22 24 32 48 64 128 256 512; do
    install -Dm644 "packaging/icons/hicolor/${size}x${size}/apps/kineticsync.png" \
      "$pkgdir/usr/share/icons/hicolor/${size}x${size}/apps/kineticsync.png"
  done
}
