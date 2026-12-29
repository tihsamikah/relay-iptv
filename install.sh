#!/bin/bash
set -eu
cd "$(dirname "$0")"
share="${XDG_DATA_HOME:-$HOME/.local/share}"
target="$share/relay-iptv/app"
mkdir -p "$share/applications"
install -d -m 700 "$share/relay-iptv" "$target"
./build.sh
python3 portable.py
install -m 644 *.py style.css relay.svg README.md "$target/"
install -m 644 video.so "$target/video.so.new"
mv "$target/video.so.new" "$target/video.so"
cat > "$share/applications/io.local.RelayIPTV.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Relay IPTV
Comment=Browse IPTV channels and play with MPV
Exec=/usr/bin/python "$target/relay.py"
Icon=$target/relay.svg
Terminal=false
Categories=AudioVideo;Video;Player;TV;
Keywords=TV;M3U;IPTV;MPV;
EOF
