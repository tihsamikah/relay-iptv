# SPDX-License-Identifier: GPL-3.0-or-later
pkgname=relay-iptv
pkgver=1.0.0rc3
pkgrel=1
pkgdesc='Desktop IPTV player with an XMLTV guide and a RAM-only live buffer'
arch=(x86_64)
url='https://github.com/tihsamikah/relay-iptv'
license=('GPL-3.0-or-later')
depends=(python python-gobject python-cairo gtk4 gdk-pixbuf2 curl ffmpeg mpv libepoxy libsecret libnotify git systemd)
makedepends=(gcc pkgconf)
optdepends=('github-cli: private update checks with gh auth' 'libayatana-appindicator: system tray' 'gtk3: system tray' 'npm: optional local EPG generation')
source=()
sha256sums=()

build() {
    cd "$startdir"
    ./build.sh
}
check() {
    cd "$startdir"
    XDG_DATA_HOME="$srcdir/testdata" python -m unittest discover -s tests
}
package() {
    cd "$startdir"
    local app="$pkgdir/usr/lib/$pkgname"
    install -d "$app"
    install -m644 *.py video.so relay.svg style.css README.md CHANGELOG.md HELP.md "$app/"
    install -Dm644 LICENSE "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
    install -Dm644 -t "$pkgdir/usr/share/doc/$pkgname" ARCHITECTURE.md CONTRIBUTING.md DATABASE.md DEVELOPMENT.md SECURITY.md
    install -Dm644 relay.svg "$pkgdir/usr/share/icons/hicolor/scalable/apps/io.local.RelayIPTV.svg"
    install -Dm644 io.local.RelayIPTV.desktop "$pkgdir/usr/share/applications/io.local.RelayIPTV.desktop"
    install -Dm755 relay-iptv "$pkgdir/usr/bin/relay-iptv"
}
