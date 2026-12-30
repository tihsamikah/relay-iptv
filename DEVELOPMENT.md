# Building and testing Relay IPTV

The supported development environment is a Linux desktop with GTK 4, OpenGL and Python 3. Arch Linux and Arch-based distributions are the primary targets. Run the following from the checkout as your desktop user.

## Build the bridge

Check the dependency list in PKGBUILD. Install missing packages with your usual package manager. A working desktop Secret Service is required for persisted Xtream logins. The tray helper uses GTK 3 separately.

```sh
pacman -T python python-gobject python-cairo gtk4 gdk-pixbuf2 curl ffmpeg mpv libepoxy libsecret libnotify git systemd gcc pkgconf
pkg-config --modversion mpv epoxy
./build.sh
```

The dependency check prints missing packages. The build compiles video.c as a shared library and renames video.so.new only after a successful build. Rebuild after changing the C interface. If loading fails, check `ldd ./video.so` and compare each ctypes argument and return type with its C declaration.

## Run the offline suite

```sh
(
    set -eu
    profile=$(mktemp -d)
    trap 'rm -rf -- "$profile"' EXIT
    export XDG_DATA_HOME="$profile/data" XDG_CONFIG_HOME="$profile/config" XDG_CACHE_HOME="$profile/cache"
    python -m unittest discover -s tests
    python -m unittest discover -s tests -p 'test_rc2.py' -v
)
```

The first command runs the suite. The second shows how to select one group. Keep tests independent of live providers. For a synthetic import benchmark and a separate loopback transport check, run each in a fresh process.

```sh
PYTHONPATH=. python benchmarks/library_speed.py
PYTHONPATH=. python benchmarks/switches.py
```

The switch benchmark opens a local socket, replaces the video consumer and checks 1,000 handoffs. It measures transport cleanup. Test actual decoding separately.

## Try the UI with a test profile

Use a separate D-Bus session so the application cannot activate the regular desktop instance. The following Bash example creates a temporary library and cleans it up after exit. Use synthetic media only. This isolates Relay preferences and the session bus but shares your desktop and network.

```bash
(
    set -eu
    profile=$(mktemp -d)
    trap 'rm -rf -- "$profile"' EXIT
    export XDG_DATA_HOME="$profile/data" XDG_CONFIG_HOME="$profile/config" XDG_CACHE_HOME="$profile/cache"
    dbus-run-session -- python relay.py
)
```

For a reproducible fixture, run these commands in a separate empty directory. Import sample.m3u into the test profile. Stop the server with Ctrl+C. This finite sample ends naturally and can exercise recovery. To test an interruption, stop the server during playback and restart it while retries remain.

```sh
ffmpeg -f lavfi -i testsrc2=size=640x360:rate=25 -t 60 -c:v mpeg2video -f mpegts sample.ts
printf '#EXTM3U\n#EXTINF:-1 group-title="Lab",Colour test\nhttp://127.0.0.1:19585/sample.ts\n' >sample.m3u
python -m http.server 19585 --bind 127.0.0.1
```

Check the picture, pause and seek, then press I to compare playback progress with buffer history. Stop playback and check that the idle inhibitor is released. For a long run, use Diagnostics → Stability test with an authorised continuous source. Record duration, cache samples, memory change, reconnects and idle gaps. A short smoke test cannot verify an eight-hour viewing session.

## Release and recovery

1. Synchronise VERSION and DISPLAY in release.py, pkgver in PKGBUILD, the README package example and the top changelog heading. Keep prior headings intact so skipped releases can be displayed.
2. Build from a clean checkout with `makepkg -s`. Test the package in a disposable Arch environment. Check the launcher, licence, documentation, upgrade from the last candidate and removal. Rehearse a per-user upgrade separately.
3. Quit Relay, including the tray, before changing a real installation. Keep the verified rollback path. A per-user install uses `./install.sh`. A system package uses pacman and snapshots existing data on first launch.
4. For a per-user rollback, use `python manage_install.py --rollback DIRECTORY` from the source tree with the exact saved directory. For a system downgrade, reinstall the previous package and use `relay-iptv --restore-data DIRECTORY` before launch. Restoring replaces current databases. Check that the chosen snapshot belongs to this installation.

See [storage](DATABASE.md) for what each backup includes and [security](SECURITY.md) before sending logs.
