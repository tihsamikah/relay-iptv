# Relay IPTV v1.1.1

Relay IPTV is a Linux desktop player for Arch Linux and Arch-based distributions. Bring your own authorised M3U or Xtream Codes source. No subscriptions, channels or guide data are included.

[Installation](#arch-linux-and-arch-based-distributions) · [Troubleshooting](HELP.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

Open **Relay IPTV** from the KDE application menu. Relay plays live HTTP(S) MPEG-TS channels in the main window. It uses libmpv for rendering, FFmpeg for timestamp correction and curl for the stream connection. It uses the first video track and passes through compatible audio and subtitle tracks. HLS playlists, DRM, catch-up and on-demand libraries are outside this version’s playback support.

## Watching TV in 1.1

- **Shift+G** opens the full guide over live TV. The current channel stays at the top of the current list. Search, change the time window or select a programme to see details. Tab to a programme row, move with the arrow keys and press Enter for details. Esc closes the overlay. B still opens the side guide in full screen and G keeps the library guide shortcut. Remap these under F1.
- **Settings → Toolbar** controls the channel banner timeout, guide opacity and lower-half layout. Selecting the playing channel keeps its connection and buffer.
- **Settings → Playback** includes optional smooth recovery. Choose Crossfade, Dim or Fade to black with a 100–1,000 ms fade and a minimum stall of 250–5,000 ms. Sound fade-in and a buffering label are separate options. A transition softens the jump after missing footage. It cannot recover the missing content.
- **Prefer reliable approved alternatives** uses local playback history. Versions with at least 60 samples are ranked by playing samples divided by playing, stalled and failure counts. Unmeasured versions keep their slots. Manual order is the default. Every tune still checks the provider policy.
- Press **I** for output drops, decoder drops, a combined rolling minute and the time and window state of the latest observation. Open **Drop history** for separate output and decoder counts over the last minute, the current display refresh rate when available and the latest 20 changes. **Reset drops** resets the on-screen counters without retuning or erasing channel history. The percentage estimates output drops using render updates and output drops. It cannot measure provider packet loss.
- **Guide coverage → Gaps in next 6 hours** finds holes of five minutes or more, including a schedule that ends early. Review assignments before changing a station.
- **Diagnostics → Playback quality → By provider** compares playing time against stalled time for channels with local history. Recording cards report interruptions and timing warnings observed while saving. These observations do not certify the recorded file.
- **Settings → Desktop → Desktop media keys** enables local MPRIS media controls. Other applications on your desktop session can read the channel title and control playback. This is off by default. Relay opens no network control port.

![Live TV guide overlay with a synthetic test channel](docs/guide.png)

![Light theme recovery settings with visible switch tracks](docs/recovery.png)

Both screenshots use generated test data. No channel subscription is included.

## Developer documentation

Start with the [architecture](ARCHITECTURE.md) or follow the [development guide](DEVELOPMENT.md) to build and test a private instance. See the [database reference](DATABASE.md), [contribution guide](CONTRIBUTING.md) and [security policy](SECURITY.md) before sharing changes or reports.

Relay IPTV is free software under the GNU General Public License, version 3 or any later version at your option (GPL-3.0-or-later). It comes without warranty. See [LICENSE](LICENSE). The Arch package places the developer guides under /usr/share/doc/relay-iptv and the licence under /usr/share/licenses/relay-iptv.

## Everyday controls

- Open **Settings → Playback → Subtitles and preferred languages**. Subtitles default to Off. Use **S** for a saved exception on the current channel. Choose **Use default** to undo an exception. Audio language order applies on the next tune. Track numbers can change between streams.
- Press **I** for session statistics. Availability estimates the proportion of sampled time playing since the first picture, excluding pauses. Buffering and reconnects count as interruptions. A fresh channel starts a new session.
- In **Guide coverage**, filter by **Current only** to find stations missing future programmes. A drop of at least 30% from the previous successful import raises a warning. Check the source before changing channel assignments.
- Quitting warns about recordings due within 15 minutes. After an unexpected shutdown, automatic playback stays off for that launch while you check the library.

- Click **Library** in the channel heading to clear group and channel filters across providers. Click the provider name to stay within that provider. Both links keep playback and the current TV guide view.
- **Providers → XMLTV guides** shows typical remaining coverage per source. Relay checks the median station end time, accounting for the source time correction. This estimate cannot guarantee coverage for an individual station. Scheduled sources can refresh at three hours remaining, at most once every two hours for early checks. The normal interval still applies. Sources with zero refresh hours remain manual.
- **Settings → General** lets you disable early refreshes or the offline **What’s New** window. The window appears once after upgrading, including skipped releases. It waits until Relay is active and idle, with no imminent recording. **Help → Release history** always shows the full changelog.
- To start passive monitoring on the next live tune, launch a closed installation with `RELAY_STABILITY_HOURS=8 relay-iptv`. Choose 8 or 24 hours. This applies to one launch and never starts playback. Closing Relay ends the test early.

- Press **B** in full screen to open an unfiltered side guide. Type to search, press **Down** for results or **Esc** to close. The opening key works normally in search after release.
- Refresh while viewing a filtered group. Relay reports the source number and indexing stage. Existing channels remain available while the replacement is built.
- In **Diagnostics → Stability test**, select 8 or 24 hours, then start the test while watching normally. Close the dialog and leave Relay running. Export the report afterwards. Check active time, interruptions, peak local streams, disk-cache samples, idle guard gaps and memory change after 600 active samples. A memory increase can reflect a filling timeshift buffer. Check trends only after it fills. An idle guard request alone cannot confirm physical display behaviour.
- For offline release checks, run `./build.sh`, `python -m unittest discover -s tests`, `PYTHONPATH=. python benchmarks/library_speed.py` and `PYTHONPATH=. python benchmarks/switches.py`. The last check uses local sockets and real curl/FFmpeg teardown without provider access or video rendering.


- Open **?** beside Settings or press **Ctrl+F1** for searchable offline help, troubleshooting, release notes and updates. **F1** opens keyboard shortcuts. Use **Shift+F10** or the Menu key on a focused channel for its context menu.
- **Settings → About** shows the version, build and installation type. Management windows remember their size. The full guide and playlist editor also remember maximisation. KDE controls placement on Wayland.
- **Help → Updates** offers Stable only or Stable and prereleases. Checks read public GitHub version tags. No GitHub account is required. Automatic notifications default to off. When enabled, Relay checks at most daily while idle. Review release notes before installing. Updates are always manual.
- **Settings → Health → Run application health check** inspects the local installation, hardware and playback state, connection policy, screensaver inhibition, database integrity, recording folder and latest built-in backup. No video stream is opened and the update row shows the last cached result.
- **Diagnostics → Stability test** records local measurements for 1, 4, 8 or 24 hours. Export report saves numeric samples, peak usage, interruption and recovery counts, recognised event types and tool versions. It excludes credentials, URLs, channel names and raw command output.

### Arch Linux and Arch-based distributions

Download the x86-64 package and matching SHA-256 file from [GitHub Releases](https://github.com/tihsamikah/relay-iptv/releases). Verify the package with `sha256sum -c relay-iptv-1.1.1-1-x86_64.pkg.tar.zst.sha256` in your download directory.

To build locally, use **makepkg -s** from the complete trusted source checkout as a regular user. The PKGBUILD uses the local files in that checkout. Install the resulting package with **sudo pacman -U ./relay-iptv-1.1.1-1-x86_64.pkg.tar.zst**. Launch **Relay IPTV** from KDE or run **relay-iptv**. For a per-user installation, keep using **./install.sh**. Choose one installation method to avoid duplicate desktop entries.

Quit Relay including its tray before maintenance. The per-user installer saves a verified copy of the app and databases in the Relay data directory. For Pacman, run **relay-iptv --backup** before upgrading and retain the previous package. A version change also triggers a database snapshot before first-launch migrations. Rollback directories contain private data. Keep them local.

- Roll back a per-user install with **python manage_install.py --rollback DIRECTORY** from the source tree. Use the directory printed during installation.
- To downgrade a system install, reinstall the earlier package, then run **relay-iptv --restore-data DIRECTORY** before launch.
- Uninstall a per-user copy with **python manage_install.py --uninstall** or the system package with **sudo pacman -R relay-iptv**. Keep or remove personal data separately. See [Troubleshooting](HELP.md) for cleanup and recovery.

## Features from Alpha 5

### Recording calendar

- Open **Recordings → Calendar & conflicts**. Pick a marked day or review upcoming recordings and conflicts over 30 days. Changing priority or cancelling a repeating schedule affects the whole repeat. Cancelling a single series episode excludes it from subsequent scans.
- Choose Low, Normal or High when scheduling. Relay warns about padded overlaps and potential live channel switches. **Keep both** retains both schedules. Higher priority wins, followed by earlier start and then queue order. The other occurrence is skipped. **Replace schedules** removes the overlapping schedules including repeats. A recording already in progress always finishes first.
- Relay estimates output size from observed bitrate. Estimates can change with stream quality. Space is compared against available disk capacity and the recording quota. Unknown rates remain unestimated until you watch the channel. No connection is opened for estimates.
- Under **Settings → Recordings**, choose zero to five retries and a delay of 5 to 300 seconds. The default is one retry after 15 seconds. Only scheduled recordings can retry, and only before the original end time. A different live channel, provider block or storage failure stops the attempt.
- Playable fragments appear as **Partial**. Relay checks unfinished recordings on startup. A successful retry writes a separate file so the original stays intact. Time lost during an outage may be missing. Check the recordings library and recent activity for outcomes. Keep Relay running and the PC awake.

### First launch

New installations offer three steps. Choose Xtream Codes or M3U and an optional guide, confirm the provider limit and regional preferences, then choose a playback profile, RAM buffer, rewind window, memory budget, recording folder and padding. Setup defaults to one stream. Existing installations keep their library and preferences and skip setup.

## Features from Alpha 4 · EPG 2.0

- Open **TV guide → Full guide**. Choose a list or **What’s on now · Favourites**. Set the channel width, row height and visible time span. Click the date to jump to a local time. The mint line marks now. Categories include green for sports, pink for films, blue for news and amber for children’s programmes. A clock marks reminders and REC marks scheduled recordings.
- Click a programme for details or right-click to schedule it. Click an empty slot or right-click a channel in the library and choose **Assign EPG**. Search all guides by station name or ID and review the next 24 hours before saving. Positive corrections move listings later. Check regional and +1 times before sharing with confirmed versions. Reset applies to the selected channel.
- Lower priority numbers win. For identical IDs Relay fills gaps from lower-priority sources, clipping overlaps at the higher-priority boundaries. For different IDs approve an assignment first. Choose **Fill gaps only** to protect provider listings or **Prefer assignment** to override them. Station assignments and corrections persist across refreshes. Global programme search uses the combined source times.
- **Providers → Guide coverage** checks current or future listings for enabled channels. Filter by provider, country, group and favourites. Strong suggestions can be selected in batches. Review ambiguous matches and prior approvals individually. These are suggestions, never automatic approvals. Coverage counts a channel once, including shared schedules and mixed-source channels.
- **Providers → External listings** accepts local XMLTV, HTTPS and gzip. **Browse community guides** reads the [iptv-org directory](https://github.com/iptv-org/epg/blob/master/GUIDES.md) on demand and lists HTTPS files. Verify source conditions before importing. Files download in full. Choose a regional file first, then optionally restrict stored programmes by station IDs or playlist country and language metadata. Leave filters empty to discover IDs that differ from your playlist.
- Optional local generation needs a trusted, prepared [iptv-org/epg checkout](https://github.com/iptv-org/epg) and npm. Enter its folder and a selection, then preview the count. Country uses XMLTV ID suffixes such as gb, language uses site codes such as en. Generation runs the local npm grab script with one connection and selected stations only. Import the generated file separately. Refresh rereads that file. Rerun generation for new listings.
- **Providers → XMLTV guides → Manage** controls source priority, correction, refresh and history. A history value of −1 follows the global setting, 0 keeps all. Filters take effect on refresh. External imports start with manual refresh. Failed, empty or wholly expired updates keep the last usable snapshot. Guide requests do not open a video stream.

## Features from Alpha 3.1

Open **Playlist tools → Open playlist editor** or use the pencil in the sidebar. The editor opens maximised. Playback can continue while you work. Scheduled playlist refreshes wait until the editor closes.

- Filter channels by provider, group, name or visibility. Changing filters clears the selection. Tick individual rows, select a page or select every matching result across pages.
- Hide, show, rename or move selected items. Moving a group moves its current channels across providers into an existing or new local group. Showing a channel leaves group hides and other filters in effect.
- Clean up prefixes, quality and codec suffixes, or change capitalisation. Find and replace is case-sensitive and supports optional regular expressions with capture references such as `\1`.
- Preview the before and after columns, then apply. Relay keeps original provider names and memberships so you can restore them. Undo and redo cover the last 20 batches across restarts, including automatic rule changes. Conflicting quick edits are protected.
- Check the totals for processed, valid, unchanged and invalid names. Skipped rows appear first with the original, current and proposed name and the reason. **Show errors only** filters the preview. **Apply valid changes** still applies the whole valid batch. Skipped rows retain any existing local name. If all results are invalid, go back and adjust the edit.
- **Save for future imports** supports channel cleanup, replacement, hiding and moves. Check the scope in the preview. Future matches use the provider, original group and original name search, independent of checked rows and visibility. Rules run in saved order for newly added channel IDs on refresh. Existing local names and moves take priority. Removing a saved rule leaves existing edits in place.
- Portable backups include moves and rules. Restoring a backup clears editor history.

## Features from Alpha 2

### Channel Versions 2.0

- Open **Providers → Channel versions**. Review a suggested set or tick several on one page, then **Review selected** to see the proposed preferred streams before grouping. Each channel stays individually accessible through its provider. The combined library shows a version count beside the preferred channel. Click the count to choose a stream manually.
- Right-click a channel and choose **Channel versions** to start a manual group. Search for a differently named version to add it. **Exclude** keeps a false match out of future suggestions. Use the **Excluded** view to allow suggestions again.
- **Balanced** weights reliability at 70%, resolution up to 20% and frame rate up to 10%. Name-based resolution estimates have half the weight of measurements. A Balanced recommendation needs at least 60 playback samples on two streams. Rankings are based on normal viewing and never initiate playback.
- Choose **Prefer** first, then **Approve fallback** for each permitted automatic switch. Use the arrows to set the order. Changing the preferred stream loads that stream’s saved permissions. Only **Save versions** applies edits. Grouping alone grants no new permissions. Removing a version from a group leaves any previous fallback permission in place until revoked.
- Optionally copy the preferred channel’s guide ID and time correction to other versions. Check regional and time-shifted schedules before replacing individual assignments. Changes survive refresh when channel IDs remain stable. Open **Grouped** to edit or ungroup a set. **Undo** is available until the Channel versions window closes.

### Recovery

**Settings → Playback → Playback profiles and tracks → Learn RAM buffer per channel** uses the existing adaptive playback setting. Maximum stability enables it. An explicit provider profile overrides the global setting.

A sustained stall raises the target by five seconds once, up to 60 seconds. After about a minute of advancing playback Relay saves that target locally for the channel and starting buffer. After five stable minutes Relay tries reducing the target by five seconds, down to the configured starting buffer. **Settings → Recovery → Recovery history** shows the current target and lets you clear learned settings.

Missing timestamps are generated where possible and corrupt packets are discarded. Relay records evidence of transfer failures, remux failures, decoder errors and timing discontinuities without saving raw player messages. Symptoms can overlap. A warning alone does not trigger a restart. Retries use 2, 4 and 8 second delays and repeat the connection check. Approved alternatives follow the interruption threshold in Playback settings. Recovery can interrupt recordings.

## Features from Alpha 1

- Press **I** while watching to see buffer, bitrate and dropped-frame graphs below the existing stream details. The popup and Diagnostics share up to 180 samples from the current channel. Scroll inside the popup when space is limited.
- Full-screen controls have more space around the programme and buttons. At narrower widths the audio and navigation controls occupy separate rows.
- On KDE, Relay requests a temporary screensaver inhibitor for visible playback, including brief buffering and reconnects. Pause, stop, hiding to the tray or exiting releases the request. Desktop policies can override it. Report the viewing mode and desktop version if the display still blanks.
- Large libraries skip unused visibility checks. The browser batches channel metadata and shares programme and logo lookups. Run `PYTHONPATH=. python benchmarks/library_speed.py` to measure synthetic imports and first-page queries in a disposable library.

This is a prerelease. Keep a copy of your previous installation and databases. The extended real-provider test remains on the [roadmap](ROADMAP.md).

## Features from v0.9

1. **Providers → Add source** imports additional Xtream accounts, M3U playlists and XMLTV guides. The existing library becomes the primary source automatically. Manage each source’s name, icon, colour, priority, refresh interval and availability. Channel sources also have connection limits and playback profiles. The global profile is the default.
2. Expand **Providers** in the sidebar to choose one source or all enabled sources. Identical group names combine automatically. **Combine groups** maps other names. Select **Manage** on a provider to exclude it from particular combined views. Saved favourites can span providers.
3. **Providers → Channel versions** groups similar names for review. Rank by local playback reliability, resolution, frame rate, priority, bitrate or language. Name-based resolutions are marked estimated. Use **Grouped** to reverse grouping and the approved fallback order to control switching. No preview connections are made.
4. The **XMLTV guides** tab controls priority and time shifts. Lower priority numbers win for a station with current or upcoming listings. Set the history window under **Settings → TV guide**. This trims the searchable guide while keeping the original local source snapshots for rebuilding. **Guide coverage** shows missing listings and proposes unambiguous name matches. Select matches and apply them, or correct individual channels.
5. **Recordings → Storage & series** sets a library size limit and low-space warning. The limit is checked periodically and may be exceeded briefly. Automatic deletion defaults to off and requires a preview. It can remove watched, saved files in the current folder when they age out or the limit is reached. **Protect** excludes a file. Schedule a series by exact title on one channel. Relay checks the local guide every 30 minutes and after updates. Episode matching recognises season and episode numbers and XMLTV numbering, then falls back to the description or airtime. Identical descriptions can group distinct broadcasts. Conflicts are queued for priority review in the calendar. Removing a rule keeps existing jobs.
6. **Settings → Backup** controls the destination, interval, retention and optional local logo thumbnails. Automatic backups default to off and run while Relay is open. Provider settings are matched by opaque source ID. Add the same sources first when transferring a library. New backups include shortcuts, layout, recording schedules and series rules. Recordings, provider addresses and logins stay local. Relay checks a SHA-256 checksum before showing the restore preview. Use trusted backups. Restoring a v0.9 file turns automatic recording deletion off.
7. **Settings → Health → Resources and stability** shows process memory and CPU, decoder, packet memory, active stream, database sizes, logo use and timings. Start a 1, 4, 8 or 24 hour test during normal playback. It samples the existing session and saves a local summary. It does not open a stream or upload data.
8. **Settings → Sidebar** controls visible sections. Expanders remember their state. The clock button opens recent searches and notifications, each with its own clear action. While watching, use **◫** to switch to compact mode with a channel list, then **Restore** to return.

## Features from v0.8

### Recording and scheduling

- Choose **● Rec** or **Ctrl+R** while watching. Record until stopped, for a duration or until the guide programme ends. The elapsed time, file size and free disk space appear above the playback bar. Select **■ REC** to stop. **Save last 90 seconds from RAM** saves up to 90 seconds from the newest available packets. Clip boundaries follow available keyframes.
- Playback and timeshift use RAM. Explicit recordings use the existing MPV demuxer, share the active connection and save MPEG-TS without re-encoding. A recording follows the incoming live feed even while playback is paused. Recording, switching and stopping share a single session. An interrupted connection can leave a partial file. Recovery can resume live playback but does not silently splice a new stream into the recording.
- **Settings → Recordings** controls the destination and default padding. The initial directory is Relay IPTV inside your Videos folder. Recordings are private files. The recorder checks for at least 128 MiB free and stops if space runs low.
- Right-click a programme in the guide or select **Schedule recording** in programme details. Pick the station if several channels match. Choose once, daily or weekly, then adjust padding. Repeats follow local clock time. Timing is approximate because channel startup, network delay and keyframes vary. Add padding to cover the beginning and end.
- Use **Recordings → Schedule** to review or cancel jobs. Relay checks padded overlaps and can replace conflicting schedules after confirmation. It handles one recording at a time. A scheduled programme can switch the live channel. An existing recording takes priority. Keep the PC awake, Relay running and the provider connection available. A missed job can start late if Relay opens while the programme is still scheduled.
- **Recordings** shows library titles, artwork and descriptions when supplied, resolution, duration, size, watched state and interruptions. Play or resume in a local window without opening a provider stream. Any existing live session continues while muted. Rename edits the library title. Delete removes the file after confirmation. The recording files and recovery history stay on this machine.

### Desktop viewing

- **Settings → Timeshift** adjusts J and K independently. Use the wheel over the timeline to seek. Hover for an estimated clock time. The RAM display estimates the additional pause time at the current bitrate and indicates when the packet budget approaches its limit.
- Select **☷** beside Favourites, or right-click a channel and choose **Favourite lists**. Create lists with coloured symbols, add a channel to several lists, drag to reorder and open a list in TV guide mode. Optional favourite surfing uses the last selected list. Choose Favourites in the sidebar to return to the original starred channels.
- **Settings → Recovery** offers opt-in frozen-picture, black-screen and audio-loss checks. They begin on the next channel with automatic recovery enabled. Video samples require a visible player. Stills, fades and quiet scenes can trigger false alarms. Audio detection skips intentional mute. Check **Recovery history** for the last 100 incidents. Only approved alternatives can be selected automatically.
- **Settings → Desktop** controls the KDE tray, close behaviour and optional login launch. The tray shows playback and recording status with local controls. Use **↘** to minimise to the tray. An idle scheduled recording may briefly map the window to initialise video before returning to the tray. Login launch and close-to-tray start disabled. The indicator needs GTK 3 and AyatanaAppIndicator3 introspection bindings. Core playback uses GTK 4.
- In full screen use **B** for the on-screen channel browser with now and next listings. Enter assigned channel numbers using digits. **Ctrl+T** sets the sleep timer for 15, 30, 60 or 90 minutes. Playback stops after an active recording finishes. Change button size and auto-hide time in **Settings → Toolbar**.

## Features from v0.7

### Timeshift and RAM

Press **Space** to pause or resume. Use **J** to rewind 30 seconds, **K** to advance 30 seconds, or drag the timeline. **End** or **Go Live** resumes near the newest available frames while keeping the normal playback buffer. The left time shows available history. The right time shows your delay relative to live. The timeline appears when MPV has a seekable range. Reconnecting, restarting or changing streams clears it.

**Settings → Timeshift** offers Off, 5, 15, 30 and 60 minutes. The default is 5 minutes with a 1 GiB packet budget. Changes apply on the next stream load. A 60-minute window at 8 Mb/s needs about 3.35 GiB plus packet overhead. The budget covers forward and backward packets. Decoder, GPU and application memory are separate. Higher bitrates can shorten history. During a long pause the paused position advances as the window fills.

Relay explicitly disables MPV disk caching. curl and FFmpeg pass data through pipes, and rewind uses the same connection and MPV RAM cache. **Settings → Diagnostics** shows the actual disk-cache flag and packet memory. The operating system controls swap. Settings, channel and guide databases, numeric measurements and backups are persistent. Downloaded artwork uses a separate RAM cache by default. **Settings → Channels → Manage logos → Clear cache** removes previous downloaded files. Custom logos use links to local files.

### Library and viewing

- **F1** opens searchable shortcuts. Click a binding, press its replacement and save. Conflicts are flagged. Esc cancels capture. Restore defaults resets the draft. Keyboard shortcuts apply in the main window outside text editing, with arrow keys scoped to video focus or full screen.
- **Ctrl+,** opens Settings. Use Appearance for dark, OLED black or light, four accent colours, interface scale and layout. Toolbar controls which player buttons and timeline appear. Relay remembers window size, maximisation and separate channel and guide divider positions.
- **Settings → Channels** chooses provider, alphabetical, channel number or custom ordering. Right-click a channel to set a number. Drag a channel onto another to insert before it. Use Select to drag a block, or choose Edit selected → Move to top. Manual moves switch to custom order and turn off favourite pinning. The order applies across groups. Recent retains chronological sorting. Numbers and custom order survive refresh for matching stream IDs and are included in portable backups.
- **Manage logos** searches names and filters missing and custom images. Missing includes empty sources, failed downloads seen in this session and missing local overrides. Choose a local image up to 8 MiB or refresh a provider logo. Reset removes a local link. Shortcut bindings, logo links, programme favourites and quality history stay on this computer.
- **TV guide → Full guide → Find programme** offers On now, Next hour, Sports and Favourites. Search checks titles and descriptions. Sports uses title and category keywords. Star a programme to highlight the same title across the guide. Manage reminders from Explore programmes and set the notice period under **Settings → TV guide**.
- **Channel health** shows 24 hours, 7 days, 30 days or all-time measurements. The new periods begin with v0.7 and use one-minute aggregates. Playback time and buffering duration use roughly one-second samples. Select a channel to compare approved alternatives and similar names. A recommendation needs at least 60 samples per candidate and two eligible versions. The score divides playing samples by total samples plus interruptions. Recommendations never change the approved failover order.

## Features from v0.6

- Press **P** or use **▣** while watching. Resize the small window as usual. Double-click the video, press **P** or click **Return** to restore the previous view. The same video surface and stream stay open. On Plasma 6, Relay uses qdbus6 and a temporary KWin script scoped to its process and window title to keep the player above other windows. If unavailable, use your window manager’s Keep Above command.
- Open the playback gear beside **Info** or **Settings → Playback → Playback profiles and tracks**. Balanced starts at 10 seconds, Maximum stability at 30 seconds with adaptive buffering, and Low latency at 2 seconds. Change a value for Custom. Adaptive buffering raises the target by five seconds per sustained stall up to 60 seconds, resetting on a new channel. Buffer targets apply on load and rebuffer. Decoder, deinterlacing, video sync, aspect and audio delay can be changed during playback. Audio and subtitle choices appear for compatible tracks in the current stream and reset on reload.
- **I** opens the expanded video, audio and performance panel. Frame totals estimate rendered frame updates plus MPV output drops for the current connection. The percentage uses that total. Live health follows playback state and flags less than two seconds of available buffer.
- Selecting the active stream again preserves playback and pause. Use **R** or **↻** beside Stop to deliberately restart. The adjustable 200 ms switch delay combines rapid requests before the provider release delay starts. Enable Stop confirmation in Playback. **↶** recalls the last watched channel in a group when session memory is enabled. Use **Recent** in full screen to browse the last 16 channels.
- **Settings → Providers** shows subscription information when Xtream supplies it, including expiry in local time, remaining days rounded up and library update times. Optional reminders run while Relay is open. Only the closest applicable threshold is sent, once per expiry date and threshold.
- **Settings → Diagnostics** shows tool versions, GPU and driver when detected, MPV backends, actual decoder, recent errors and the last 180 playback samples in memory. Backend listings indicate MPV support. Check the current decoder while playing to see which backend is in use. Export saves a private JSON report with version numbers, numeric samples and predefined error categories. No channel names, account details or URLs are included.

## Features from v0.5

### Alternative streams and health

Right-click a channel and choose **Alternative streams**. Add a suggestion or search for another channel, arrange the list with the arrows, then choose **Save order**. An empty list disables switching for that channel. Name matching removes common resolution markers. When at least 60 samples are available, suggestions with measurements are ordered by playing time relative to total samples and interruptions. Only the saved order controls playback.

Under **Settings → Playback**, choose the number of interruptions in five minutes required to switch (default two). An interruption means the freeze timeout or disconnection threshold was reached. Short buffering events alone do not switch channels. Keep reconnects enabled for thresholds above one. Relay closes the current stream first, honours the release delay and checks account usage before each attempt. A full account blocks playback. Each saved alternative is tried at most once per tuning session. Manually selecting a different channel starts a new session.

**Channel health** uses only playback sessions. Playing percentage is the fraction of roughly one-second samples in which the video clock advanced. Paused time, initial buffering and retry delays are excluded. Interruptions are counted separately and can include failed starts. Bitrate is averaged from available FFmpeg samples. This is a local viewing record, not a measurement of provider uptime. Turn off collection in Settings. Health history and reminders stay on this machine.

### Programme guide

- Click a programme to see its description, category and artwork when the XMLTV source supplies them. Click the channel name to tune. Green indicates sport, blue news, rose movies and amber children's programmes. A vertical marker shows the current time.
- **TV guide → Full guide → Find programme** searches current and upcoming programme titles across XMLTV stations. Results use source schedule time and appear in pages of 60. Choose a future programme to set or cancel a reminder. Leave Relay running for KDE notifications at the configured lead time.
- Click an empty time slot or right-click a channel and choose **Assign EPG**. Search station names or IDs, select the match, set a time shift in minutes and save. A positive shift moves programmes later. Matching and offsets apply to channel listings, programme details and the full-screen banner. Global search uses the original station times.
- Choose 30, 60 or 120 minutes per column. Each view spans four columns. Refresh XMLTV once to populate the new fields if using an older local guide.

### Filters, editing and changes

- **Filters** combines a label-based resolution, provider country and language tags, required words and excluded words. Quality is inferred from names without opening any streams. Country and language use the provider's metadata or exact group tags. Missing information can prevent matches. Name a filter and choose **Save & apply**. Reopen Filters to edit, delete or apply it again after refresh. Unnamed searches use the Quick filter slot.
- **Select** enables multi-selection. Ctrl-click toggles a channel, Shift-click extends within the page, and Ctrl+A selects the page outside text fields. Selections can span pages. Choose **Edit selected** to add a group, hide or show channels, or replace text in their names. Esc clears selection. Individual hiding can require confirmation in Settings.
- **Changes** compares the latest successful refresh against the previous import of the same source. It lists added, removed and changed streams, plus new and removed groups. A stream URL change can appear as a removal and addition. No original URLs enter the comparison report. Notification delivery depends on KDE settings.
- Set a layout preset, font size, minimum row height and logo size under **Settings → Appearance**. Jump to any page using the page number, or select **◎** during playback to locate the playing channel. Scrollbars occupy their own space beside the list.

## Provider connection limits

**Settings → Providers** shows the latest Xtream account count and reported maximum. Relay checks every minute while open, before opening or recovering a stream, and on **↻** beside the connection meter. The sidebar displays usage against the effective limit. Each account defaults to one stream. A lower positive provider maximum takes precedence.

When switching, Relay closes its old connection, waits two seconds by default, then checks availability. If the provider still counts a recently closed connection, Relay checks again after two seconds. A full account blocks playback. Stop playback on the other device and select the channel again. Relay cannot reserve a slot or guarantee that a provider's count reflects simultaneous changes on another device.

**Block when usage is unknown** is enabled by default. Turning it off allows attempts when counts cannot be read. Explicit account rejection still blocks playback. M3U playlists have no account counter. Relay keeps one local stream open at a time for all sources.

## Watch and browse

- Drag the divider at the right edge of the groups panel to resize it. Double-click the divider to reset to 240 pixels. The chosen width is saved between sessions.
- Click the speaker or press **M** to toggle mute, including in full screen. Muting preserves the volume setting across channels and restarts. The shortcut is inactive while typing in a search field.
- Select a channel to play. Drag the divider to resize video. **Space** pauses, **F** or double-click toggles full screen, and **Esc** exits full screen. Stop returns to the library. Use **☰** to show groups during playback.
- **Ctrl+F** searches the selected group. Choose **All channels** for a library-wide search. Use the star for favourites and **+** to create a custom group or assign a channel to several groups.
- **Manage → Provider groups** lets you filter and hide groups in bulk. Unticked groups disappear from the sidebar and All channels. Saved lists, favourites and history stay accessible. Removing a custom group leaves provider channels intact. Saved channel associations follow exact stream URLs.
- **TV guide** shows two hours in local time. Use the hour and day controls or **Now**. Hover for full titles and times. Click a row to tune the live channel. Listings need a matching XMLTV identifier and date. The green line marks the current time.
- The last channel, group, search, page and scroll position are saved. **Resume** opens the last channel live. Autoplay is off by default. Settings controls both options.

## Full-screen viewing and statistics

Move the pointer to show the controls. They and the cursor hide after five seconds of inactivity by default. The banner displays the channel, current programme, progress and remaining minutes when the guide has a matching entry. Use the star to toggle a favourite and **Favourites** to tune a saved channel.

| Shortcut | Action |
| --- | --- |
| P | Toggle picture-in-picture |
| R | Restart the current stream |
| Ctrl+R | Recording controls |
| B / digits | Full-screen browser / numbered channel |
| Ctrl+T | Sleep timer |
| F1 / Ctrl+, | Shortcuts / Settings |
| J / K / End | Back 30 seconds / forward 30 seconds / Go Live |
| I | Toggle live stream information |
| ↑ / ↓ | Next / previous channel in the current results, including across pages |
| ← / → | Lower / raise volume by five points |
| L | Switch back to the previous channel from this run |
| G | Return to the programme guide |
| M / Space | Toggle mute / pause |
| F / Esc | Toggle / exit full screen |

Arrow keys control playback in full screen or when video has focus. Click **Info** or press **I** for playback status, resolution, frame rate, codecs, bitrate, hardware decoding, buffered seconds, dropped frames and reconnect count. A dash indicates unavailable data. Bitrate uses MPV’s audio and video measurements when available and the average FFmpeg transport bitrate otherwise.

## Playlist tools

- Click the **pencil** on a channel or group to rename it in place. Press Enter or click the tick to save. Escape or the cross cancels. Clear a channel or provider group name and save to restore its original label.
- Click the **crossed-out eye** to hide a channel or provider group immediately. **Undo** stays below the channel list for ten seconds. Use **Manage → Provider groups** to show hidden groups later. Click **Playlist tools → Hidden channels** to bring it back. The **Duplicates** view groups all visible entries with matching provider names, ignoring case. Different qualities can share a name. Nothing gets removed automatically.
- Drag a group onto another in the same section to reorder it. **Playlist tools → Groups** lets you rename groups. Use **Bulk visibility** to tick multiple groups or show and hide all filtered groups.
- **Hide rules** stay active after refresh. Group and channel rules apply to parts of the original name. Country and language rules match whole tags in provider group names or country and language metadata from imported playlists. Use the spelling supplied by the provider. Refresh older playlists to load any available metadata. Rules hide channels from normal browsing while leaving saved lists accessible.
- **Export & backup → Export current results as M3U** saves the current group or view with its search and visibility filters across every page. This file contains playable stream URLs and may expose provider credentials. Store it privately and transfer it only to a trusted device. An exported playlist does not enforce Relay’s connection limits.

## Backup and restore

In **Playlist tools → Export & backup**, save a portable **.relay** file containing settings, connection policies, favourites, channel nicknames, custom groups, hidden entries, ordering, rules, saved filters, guide matches and alternative priorities. Provider logins, stream URLs, programme guide data, searches and history are excluded. User-entered names and rules are included, so avoid putting passwords in those fields.

On another machine, add the same provider or playlist before restoring. Saved connections and channel edits need matching provider or stream identifiers. Stop playback first. Restore replaces supported preferences and lists after confirmation, while retaining installed sources and history. The installer saves preferences before upgrading an existing installation. Restoring creates another safety copy automatically. Use **Open backups** to find these files.

## Sources and updates

Open **Providers → Add source → Xtream Codes**. Enter the provider base URL including the scheme and port, username and password. Prefer HTTPS. Tick the XMLTV option to add or update its guide, or leave it unticked to retain the existing guide. **M3U & XMLTV** accepts local files and HTTP(S) URLs. A successful import replaces the active library for that source. Failed imports leave the previous database in place.

Refresh reloads enabled sources. New Xtream feeds default to a 24-hour refresh. File and URL imports default to manual refresh. Set the interval to zero for manual updates. Optional disk logo caching keeps scaled images for a week and periodically trims to 3,000 files. Missing images show initials. Disable downloads in Settings.

Settings also controls hardware decoding, initial buffer (10 seconds) and freeze timeout (15 seconds). A stalled playback clock or disconnected stream triggers up to three reconnects with increasing delays. Intentional pauses suspend detection. A minute of healthy playback resets the retry count. Use R to restart manually, or select the channel again after a terminal failure.

## Privacy and installation

Only import trusted sources. HTTP sends credentials unencrypted. The Xtream login goes to your desktop keyring through secret-tool. If the keyring cannot save it, log in again next time. Old keyring entries can be removed in your keyring manager. Playback passes the URL to curl through a private pipe. Neither curl nor FFmpeg receives the URL on its command line. This protection applies to the desktop app from v0.2 onward.

Keep the local data directory private. M3U sources and stream URLs can contain plaintext credentials. Xtream uses account references and stream IDs. Logo requests contact the hosts specified by your provider. Databases and cached images are in ~/.local/share/relay-iptv or the equivalent XDG_DATA_HOME location.

Run ./install.sh to rebuild the native video bridge and update the per-user launcher. Requires Python 3, PyGObject, Pycairo, GTK 4, GdkPixbuf, curl, FFmpeg with ffprobe, MPV with libmpv headers, libepoxy, GCC, pkg-config and libsecret. Run ./build.sh before starting ./relay.py directly on a different machine. Close Relay before reinstalling. No system service or login autostart is required.

## Development

Start with `./build.sh` and run `./relay.py` from the repository root. Run `python -m unittest discover -s tests` for offline library tests. Use synthetic fixtures for testing. Keep account details, provider exports, logs and screenshots out of Git.

See the [changelog](CHANGELOG.md) and [release checklist](ROADMAP.md).
