# Maintainer: LiveDieRepeatDev
pkgname=kineticsync
pkgver=1.0.0
pkgrel=1
pkgdesc="Sync KineticWE and Noctalia settings across machines with GitHub"
arch=('any')
url="https://github.com/LiveDieRepeatDev/KineticSync"
license=('MIT')
depends=('python' 'python-gobject' 'gtk4' 'libadwaita' 'git' 'github-cli')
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
}
