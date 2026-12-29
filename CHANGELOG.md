# Relay IPTV changelog

## 0.3.0

- Added per-account connection limits, provider usage monitoring and preflight checks for channel changes and recovery. The default is one stream and a two-second release delay.
- Made the group sidebar resizable with a saved width and double-click reset.
- Added a speaker button and M shortcut that preserve mute and volume across channel changes.
- Excluded blocked playback attempts from Recent.

## 0.2.0

- Embedded libmpv video, playback controls and full screen.
- Added freeze detection, automatic reconnects and configurable buffering.
- Added a two-hour programme grid, custom groups and hidden groups.
- Added scheduled Xtream updates, logo caching and session restore.
- Moved playback URLs out of child process command lines.

## 0.1

- Introduced paged SQLite browsing, favourites and recent channels.
- Added M3U, XMLTV and Xtream Codes live TV imports.
- Added timestamp correction for live MPEG-TS playback.
