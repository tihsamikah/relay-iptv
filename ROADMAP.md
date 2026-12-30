# Relay IPTV desktop roadmap

**v1.0.0 Stable** is available for Arch Linux and CachyOS with KDE Plasma on Wayland. It retains the RC3 playback engine and data formats.

## Remaining validation for 1.0

- [ ] Monitor a real 8–24 hour viewing session. Check memory after the buffer fills and confirm physical screen dimming is inhibited during playback and restored on pause and stop.
- [ ] Confirm preferred subtitle languages on live channels with different track orders.
- [ ] Repeat the Arch VirtualBox checks with the stable package. Include installation, upgrade, playback, timeshift, recording, backup, restore and removal.

Local tests use generated media and isolated package roots. The checks above remain open for private testing.

The starting point is [v0.9.0](https://github.com/tihsamikah/relay-iptv/tree/v0.9.0), with libmpv and FFmpeg for playback and 47 automated tests passing at release. The checklist below includes enhancements to existing features and checks to repeat before release.

Alpha 1 checks used muted local video on KDE Wayland. The desktop reported an active inhibitor during windowed, full-screen, compact and picture-in-picture playback and released it on pause and stop. Physical idle behaviour remains on the validation list above.

## Release history

| Milestone | Work |
| --- | --- |
| Alpha 1 | Screensaver fix, full-screen overlay spacing, desktop polish and large-library performance |
| Alpha 2 | Channel Versions 2.0 and intelligent recovery |
| Alpha 3 | Advanced playlist editor |
| Alpha 4 | EPG 2.0, alternate guide sources and matching |
| Alpha 5 | Recording reliability, conflict management and first-run setup |
| Beta 1 | Arch packaging, updates, documentation and troubleshooting |
| Beta 2 | Library performance, theme and shortcut fixes, refresh, playback and recording reliability |
| RC1 | Integration tests, upgrade rehearsal and extended playback testing |
| RC2 | Fix subtitle preferences resetting and verify persistence across upgrades |
| RC3 | Developer documentation, source comments, GPL-3.0-or-later licensing and packaging checks |
| v1.0 stable | Private stable build with remaining field checks tracked above |

## RC2 verification

- [x] Save subtitle defaults, individual channel choices, preferred languages and the remappable S shortcut. Check the Off setting after a forced reconnect.
- [x] Show session timing, buffering and average bitrate in Stream information.
- [x] Flag current-only listings and reduced guide imports. Show source refresh times and filtered coverage.
- [x] Offer recovery actions with safe network and playback error messages.
- [x] Check dropdown hover across three themes and the ultrawide layout at 130% application scale.
- [x] Guard shutdown during updates, release playback resources and offer a health check on unexpected restart.
- [x] Warn before quitting near scheduled recordings and identify partial files after interruption.
- [x] Exercise a synthetic 500,000-channel library and 1,000 local transport handoffs with connection and descriptor checks.

## RC1 verification

- [x] Add per-source guide coverage, early refresh with a cooldown and manual-source protection.
- [x] Show offline upgrade notes once, including skipped versions, and defer during playback or recording.
- [x] Improve dropdown, tooltip and selected count contrast. Show Relay IPTV in the sidebar.
- [x] Verify Library and provider navigation with active filters and uninterrupted playback.
- [x] Exercise pause, seek, Go Live, refresh, recording interruption, recovery and RAM-only caching with a local test stream.
- [x] Repeat 500 loopback handoffs and the synthetic library benchmark. At 500,000 channels the selective query median was 20.6 ms, with 0.49 ms for the unfiltered first page and 0.57 ms for a group.

Beta 2 previously passed clean installation, setup, credentials, playlist import, guide import and theme checks in the guest.

## Beta 2 fixes and checks

- [x] **Recording calendar** — In the Light theme, the date grid stays black. Match the grid, headings, navigation and selected date to the active theme. Check the TV guide date picker too, and verify Light, Dark and OLED.
- [x] **Full-screen side guide** — Pressing `B` opens On now & next and also types a “b” into search, filtering the list. Open with an empty, focused search field and an unfiltered list. Check remapped shortcuts and confirm that typing “b” afterwards works normally.

Beta 2 checks used generated data and a local transport stream. With 500,000 channels, the median selective query took 18.18 ms (Beta 1 took 53.78 ms) and the first unfiltered page took 0.44 ms (previously 1.07 ms). These are database timings from one machine. Group queries remained under 0.5 ms. The loopback check completed 500 connection handoffs. A forced disconnect preserved a playable partial recording and playback resumed. Refresh preserved the current stream, group, search and scroll position.


## Desktop and privacy commitments

- Keep playback buffering and timeshift in RAM. Only explicit recordings and clip exports save video. Settings, guide data, library indexes and backups may persist locally.
- Respect the provider limit, defaulting to one stream. Use measurements from ordinary viewing. Never open extra streams to probe quality or populate previews.
- Keep credentials local and match channels locally without uploading playlists.
- Keep external guides and update checks optional. Avoid unnecessary network services, remote control servers, mobile companion apps, mandatory cloud accounts, telemetry and advertising.

## 1. Channel Versions 2.0

- [x] Show equivalent streams as one expandable channel. List each version’s provider, resolution, frame rate, reliability and preference order.
- [x] Allow manual grouping of differently named channels, permanent exclusions for false matches, bulk review and approval, and undo.
- [x] Let users choose a preferred stream and arrange approved fallbacks on the same screen. Keep grouping and permission to switch separate.
- [x] Recommend a version from viewing history. Add a Balanced ranking that weighs quality, frame rate and reliability. Distinguish measurements from estimates and insufficient history.
- [x] Share confirmed guide assignments across equivalent versions and preserve selections after refresh.

## 2. Intelligent playback recovery

- [x] Remember successful buffer settings per channel. Increase the RAM buffer during repeated stalls and gradually reduce it after sustained stability.
- [x] Improve handling of invalid audio and video timestamps. Distinguish network, decoder and timing faults where possible.
- [x] Recover after temporary outages, detect repeated reconnect failures and try approved alternatives in order within connection limits.
- [x] Explain recovery actions in notifications and retain a detailed local history.
- [x] Verify that selecting the active channel again preserves playback, pause state, buffer and connection.

## 3. Large playlist performance

The v0.9 migration handled 53,936 channels, 33,337 visible channels and 286,389 programme entries. Use those counts as a realistic benchmark. Keep private library data out of test fixtures.

- [ ] Measure and improve startup, channel search, group navigation and scrolling.
- [ ] Reduce memory use, improve logo caching and eliminate unnecessary database writes.
- [ ] Process incoming playlists and database maintenance in the background. Use incremental updates where practical.
- [x] Keep the existing library searchable and playback uninterrupted during refresh.
- [x] Benchmark synthetic playlists at 50,000, 100,000, 250,000 and 500,000 channels.

## 4. Advanced playlist editor

- [x] Provide a full-window editor with multi-selection for channels and groups. Support bulk hide, unhide, rename and move operations.
- [x] Support find and replace, optional regular expressions and removal of provider prefixes, quality labels and codec suffixes.
- [x] Preview changes before applying them. Preserve original names and provide multi-level undo and redo.
- [x] Save editing rules and apply them to new channels after refresh. For example, display “UK | BBC ONE FHD” as “BBC One” while retaining the original label.

## 5. EPG 2.0

### Guide layout and navigation

- [x] Build a full-window guide with adjustable channel width, row height and timeline zoom.
- [x] Add a prominent current-time marker, date and time navigation, programme details and colour-coded categories.
- [x] Show recording and reminder indicators, improve empty listings and add a “What's on now” view across favourites.

### Optional external listings

- [x] Integrate [iptv-org/epg](https://github.com/iptv-org/epg) and its [community guide directory](https://github.com/iptv-org/epg/blob/master/GUIDES.md). Start with compatible pre-generated XMLTV feeds. Offer local generation separately.
- [x] Allow selective downloads by country, language and relevant channels. Respect source usage conditions and avoid excessive requests.
- [x] Manage each guide’s priority, refresh schedule, time correction and retention. Show availability, last successful refresh, downloads and errors.
- [x] Keep the last usable guide if an update fails. Fetch listings independently of video playback without using another stream slot.

### Fallback and gap filling

| Provider schedule | Alternate schedule | Default behaviour |
| --- | --- | --- |
| Current and complete | Available | Keep provider listings |
| Missing or expired | Available | Use the approved alternate |
| Partial | Available | Fill uncovered time ranges without duplicating or replacing valid programmes |
| Missing | Missing | Flag the channel for review |

- [x] Implement fallback by station and by uncovered time range. Allow a preferred external source to override incorrect provider listings.
- [x] Add **Assign EPG** to the channel context menu. Search across sources, preview programmes and times, apply a correction and save or reset the assignment.
- [x] Let users share one schedule across confirmed equivalent versions. Check regional and time-delayed variants such as +1 before sharing.
- [x] Preserve approved mappings across refreshes and offer to reuse them when changing providers where channel identities match.

### Matching and coverage

- [x] Use TV guide IDs, names, aliases, country, language, region, prior approvals and equivalent streams. Account for common prefixes and quality suffixes.
- [x] Show confidence ratings. Support bulk approval of strong matches and individual review of ambiguous ones.
- [x] Report total coverage, provider, external and shared listings, missing or expired schedules and suggested matches. Filter by provider, country, group and favourites.

## 6. Recording reliability and conflicts

- [x] Add a calendar of upcoming recordings and a central view of conflicts. Allow priorities and warn before a schedule conflicts with live viewing or another recording.
- [x] Estimate file sizes from observed bitrate and warn about insufficient disk space in advance.
- [x] Improve series scheduling and duplicate episode detection. Add configurable retries and improve recovery of partial recordings.
- [x] Report completion and explain failures. Verify that live recording shares the existing connection and respects the configured provider cap.

## 7. First-run setup

- [x] Welcome new users and offer Xtream Codes or M3U import.
- [x] Confirm the provider connection limit, guide sources, preferred countries and languages.
- [x] Select a playback profile, RAM buffer, timeshift budget and recording preferences before importing the library.
- [x] Skip the wizard on upgrades and preserve existing settings.

## 8. Native Arch packaging and updates

- [x] Supply a PKGBUILD and installable Arch package with dependency handling, KDE menu entry and application icon. Retain the installation script.
- [x] Show version information and release notes in the app. Offer optional update notifications from GitHub.
- [x] Back up configuration before upgrades and provide a tested rollback path.
- [x] Support clean uninstallation with a separate choice about removing personal data.

## 9. Interface refinement

### Reported issue for Alpha 1 — full-screen playback EPG

- [x] Increase internal padding on all four sides. Inset the channel title, programme text, Browse, Sleep, Info and Exit from the panel border.
- [x] Separate the timeshift slider, now and next text, programme progress bar and bottom controls. Give buttons consistent margins and spacing.
- [x] Check the overlay on ultrawide and smaller displays. Keep all information and controls readable and accessible.

### Stream Information popup — live graphs

- [x] Show the three Diagnostics graphs beneath Performance in the Stream Information popup (I). Keep the existing video, audio and performance figures visible.
- [x] Match the Diagnostics colours, units and current values for buffer duration in seconds (teal), bitrate in Mb/s (purple) and cumulative dropped frames (orange).
- [x] Reuse the existing 180-sample history so the graphs show recent playback as soon as the popup opens and update live without extra polling or stream connections.
- [x] Check padding, label readability and graph sizing in windowed and full-screen playback, including smaller displays.

### Desktop consistency

- [x] Standardise margins, padding, icons, button sizes and scrollbar clearance. Review high-DPI scaling and ultrawide layouts.
- [x] Make management windows resizable and remember dimensions and positions where the desktop supports them.
- [x] Improve keyboard navigation, context menus, tooltips and the stream information overlay.
- [x] Redesign About and add integrated help, usage documentation and troubleshooting.

## 10. Stability, diagnostics and release testing

### Reported issue for Alpha 1 — screensaver during playback

- [x] Inhibit the screensaver and automatic display blanking where supported during active playback on KDE Plasma and Wayland.
- [ ] Verify windowed, full-screen, compact and picture-in-picture playback. Keep inhibition active through brief buffering and reconnects.
- [x] Restore normal idle behaviour on pause, stop and exit. Leave permanent desktop power settings unchanged.

### Diagnostics

- [x] Improve CPU, memory, RAM buffer, decoder and active connection reporting.
- [x] Track interruptions and reconnects in extended stability reports.
- [x] Verify that exported diagnostics automatically redact provider credentials and stream addresses.

- [x] Add a local application health check without opening a video connection.

### Release acceptance targets

These are planned checks. Record actual results and outstanding issues during RC testing.

| Test | Target |
| --- | --- |
| Continuous playback | Run 8–24 hours with a real provider. Review peak RAM, interruptions and reconnects |
| Memory | No sustained unexplained growth |
| Playlist capacity | Test through 500,000 synthetic channels |
| Playback and timeshift | MPV disk cache stays disabled |
| Connection cap | At most one simultaneous live connection on a single-stream account, including recovery and recording |
| Channel switching | Exercise 500 switches and verify connection release |
| Playlist refresh | Continue playback without interruption |
| Network interruption | Recover after connectivity returns |
| Invalid timestamps | Continue playback where recoverable |
| Recording interruption | Preserve a playable partial file where possible |
| Screensaver | Stay awake during viewing and restore normal idle behaviour afterwards |
| Backup and restore | Verify integrity and restored settings |
| Upgrade from v0.9 | Preserve preferences, library edits, favourites, schedules and connection limits |

## After v1.0

**Next release · Switch visibility**

- [ ] Give off switches a clearly visible track and border in the Light theme. Keep the thumb distinct at both ends and use the accent colour when on. Check Settings → Recovery and other switches in Light, Dark and OLED before interaction, on hover and with keyboard focus.

| Proposed release | Direction |
| --- | --- |
| v1.1 | Smooth Playback Recovery, full guide overlay, further EPG and recording enhancements |
| v1.2 | Optional catch-up television |
| v1.3 | Further performance and personalisation improvements |

### v1.1 proposal — Smooth Playback Recovery

Soften the visible jump when live video resumes after a stall. A transition cannot restore missing footage.

- [ ] Add an optional **Settings → Playback → Smooth Recovery** control, off by default. Offer Crossfade, Dim and Fade to black, a 100–1,000 ms transition duration and a minimum stall duration.
- [ ] Detect stalls using playback progress and buffering signals. Ignore intentional pauses, static scenes and timestamp corrections that leave playback moving.
- [ ] Hold the last displayed frame during a stall. Start the return transition only when fresh frames are playing, including after a reconnect. Offer gentle audio fades and a subtle buffering indicator as separate options.
- [ ] Apply effects only to playback output. Preserve the original stream and recordings, keep buffering in RAM and avoid extra connections or re-encoding.
- [ ] Test with live sport and simulated interruptions. As a starting point, ignore stalls under 250 ms, crossfade on recovery below one second, dim at one second and fade towards black after three seconds. Check for false triggers, added delay and audio sync issues before settling on defaults.

### v1.1 proposal — Full guide over live TV

- [ ] Toggle the full TV guide over playback with a configurable shortcut (suggested `Shift+G`). Keep `B` for the side guide and `G` for the separate guide. Close with `Esc` and return focus to playback.
- [ ] Open at the current time with the playing channel highlighted. Keep video and audio running on the same connection while browsing. Selecting the current channel should preserve its buffer.
- [ ] Allow 50–100% background opacity while keeping text and controls fully opaque. Consider an optional layout covering the bottom 40–60% of the screen.
- [ ] Support keyboard and mouse navigation, programme details, reminders and recording schedules. Keep the opening shortcut out of search.

---

# Relay IPTV 0.9 checklist

- [x] Multiple independent providers
- [x] Unified channel library and favourites
- [x] User-approved channel version grouping
- [x] Multiple XMLTV sources and guide matching
- [x] Recording storage controls and series rules
- [x] Verified scheduled backups and restore preview
- [x] Resources dashboard and passive stability testing
- [x] Compact player, sidebar controls and activity history

# Relay IPTV 0.8 checklist

- [x] Live recording over the active connection.
- [x] Scheduled recordings with padding, repeats and conflict checks.
- [x] Local recording library with resume and watched filters.
- [x] Configurable timeshift controls and RAM clip export.
- [x] Named favourite lists with independent order and guides.
- [x] Optional signal checks and recovery history.
- [x] KDE tray and optional login launch.
- [x] Full-screen browser, channel numbers, volume overlay and sleep timer.

# Relay IPTV 0.7 checklist

- [x] Add an in-app Keyboard Shortcuts page listing every shortcut, grouped by task. Show when a shortcut depends on full screen, video focus or another mode.

- [x] RAM timeshift and a live memory readout.
- [x] Custom ordering, numbering, pinning and bulk moves.
- [x] Programme discovery, favourite titles and reminder management.
- [x] Logo manager with optional local overrides.
- [x] Quality history and alternative comparisons.
- [x] Sidebar settings, themes, scaling, toolbar and layout memory.

# Relay IPTV 0.6 checklist

- [x] Single-session picture-in-picture.
- [x] Playback profiles, decoding, sync, tracks and buffering controls.
- [x] Group recall, recent channels, restart and switch controls.
- [x] Subscription dashboard and expiry reminders.
- [x] Diagnostics and private export.

- [x] Ignore repeat clicks on the same stream while connecting, playing, buffering, paused or recovering. Compare stream IDs before resetting playback or requesting another connection. Preserve the buffer, pause state and failover order. Allow a new attempt after Stop or a terminal failure, and allow distinct streams with identical names.
- [x] Give Stream Information 16–20 px of internal padding on all sides, a slightly wider panel and more space under the heading. Check both windowed and full-screen playback.

# Relay IPTV 0.5 checklist

- [x] Approved alternative streams with one-connection safeguards.
- [x] Detailed programme guide, search, reminders and matching.
- [x] Saved filters, multi-selection and bulk editing.
- [x] Passive channel health monitoring.
- [x] Playlist comparisons and notifications.
- [x] Appearance controls and faster navigation.

- [x] Reserve space between the scrollbar and Hide in TV guide listings. Check the channel list, group sidebar and other scrollable lists for the same issue. Verify that dragging the expanded scrollbar cannot trigger a row action, including at narrow widths.

# Relay IPTV 0.4 checklist

- [x] Playback statistics overlay and keyboard toggle.
- [x] Full-screen controls, programme banner, favourites and previous channel.
- [x] Group ordering, channel and group names, multi-group visibility, hide rules, duplicate review and M3U export.
- [x] Portable settings backup and restore with automatic safety copies.

# Relay IPTV 0.3 checklist

## Provider connection limits
- [x] Show reported active and maximum Xtream connections when available.
- [x] Let users set a provider limit, defaulting to one stream.
- [x] Respect the limit during channel changes and recovery. Allow a configurable release delay and show when connection information is unavailable.

## Group sidebar
- [x] Add a draggable divider, double-click reset and saved width.
- [x] Keep collapse and expand accessible.

## Audio controls
- [x] Add a mute button beside the volume slider with a volume-sensitive icon.
- [x] Support M in full screen and preserve mute across channel changes without losing the previous volume.
