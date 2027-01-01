# Relay IPTV changelog

## 1.1.1

- Click Library or a provider in the heading without crashing during navigation.
- Overlapping guide entries now share a single timeline without stacked titles in Shift+G. Programme details and recordings retain the original times.
- Drop history shows separate output and decoder totals for the last minute and the display refresh rate when available. Earlier drops are distinguished from ongoing drops.

## 1.1.0

- Press Shift+G during playback to browse the full guide over live video. Esc closes it.
- Press I to inspect output and decoder drops or reset the live counters.
- Find optional smooth recovery and reliability-based failover in Settings → Playback.
- Choose desktop media controls, channel banners and guide opacity in Settings.
- Check six-hour guide gaps, compare provider playback quality and review recording interruptions.
- See clearer switch tracks across themes. Smooth recovery, smart ordering and desktop controls start off.

## 1.0.0

Welcome to Relay IPTV 1.0 Stable
- This release carries forward RC3 playback and settings. No playlist reimport is needed.
- Press B for the side guide in full screen, G for the TV guide and I for playback statistics.
- Press S to toggle subtitles for the current channel. Set your default under Settings → Playback.
- Timeshift uses RAM. Recordings use the folder selected in Settings → Recordings.

## 1.0.0-rc.3

Documentation
- Follow a channel from selection to playback, reconnect and recording in the new architecture guide.
- Find build instructions, offline tests, database notes, contribution guidance and private reporting instructions.
- Read source comments on RAM buffering, provider limits and the GTK video bridge.

Packaging
- Include the developer guides and GNU GPL v3 or later licence in both installation formats.
- Playback behaviour, settings and database formats are unchanged from RC2.

## 1.0.0-rc.2

New features
- Save subtitle defaults, channel exceptions and preferred languages. Press S to toggle subtitles on the current channel.
- Press I for viewing time, availability, interruptions, timing warnings and average bitrate.
- Find channels with only a current listing, check guide refresh times and refresh individual sources from Guide coverage.

Improvements
- Scale tooltip padding and highlight keyboard focus across themes.
- See clearer playback failures and retry without re-entering a channel address.
- Review upcoming recordings and scheduling conflicts before quitting. Distinguish retained partial files from recordings saved after a retry.

Fixes
- Preserve subtitle choices on reconnect and across upgrades. Subtitles start off unless enabled.
- Wait for library updates and recording finalisation before quitting. Offer health checks after an unexpected shutdown.

## 1.0.0-rc.1

New features
- See typical remaining coverage for each guide. Scheduled guides can refresh early when fewer than three hours remain.
- Read changes since your previous release in this offline window. Find the full history under Help.

Improvements
- Click Library or a provider in the channel heading to clear filters and browse without leaving playback.
- The sidebar now shows the full Relay IPTV name and version.

Fixes
- Improved dropdown hover colours, tooltip contrast and selected group counts across themes.

## 1.0.0-beta.2

- Matched calendars, popovers and dropdowns to Light, Dark and OLED themes.
- Fixed the full-screen guide opening key leaking into search. Down moves to results. Esc dismisses Stream Information first. Restoring shortcuts resolves duplicate and reserved keys.
- Accelerated selective name searches and unfiltered counts, reused group buttons, prioritised recently used logos and removed redundant provider indexes.
- Added per-source refresh progress, protected previous snapshots on publication failure and preserved scroll position with an active search.
- Shortened recovery when the network fails with an empty buffer. Allow a brief timestamp correction window. Require RAM-only packet caching.
- Discard stale connection checks and show the age of provider readings and any lower effective limit in Diagnostics.
- Check recording space before switching channels. Explain missed recordings and preserve local repeat times across daylight-saving gaps.
- Added offline tests, a loopback handoff benchmark and stability measurements for memory after warm-up, disk cache and idle inhibition.

## 1.0.0-beta.1

- Added a native Arch package and per-user upgrade, backup, rollback and removal tools.
- Added opt-in private GitHub checks, release history and searchable offline help.
- Added application health checks and expanded private diagnostics and stability reports.
- Improved keyboard access, window size recall, focus indicators and theme contrast.

## 1.0.0-alpha.5

- Added a recording calendar, conflict review, schedule priorities, bitrate estimates and live channel warnings.
- Improved episode recognition and series cancellation. Scheduled retries preserve retained partial files and report recording outcomes.
- Added guided first-run setup for providers, listings, language, playback, RAM and recording preferences. Existing libraries skip setup.

## Alpha 4 fixes

- Fixed dark row backgrounds in the light theme and improved contrast in Settings, the channel list and both guide views.

## 1.0.0-alpha.4

- Added a full-window TV guide with saved sizing, a date picker, timeline zoom, reminders, recording markers and a current favourites view.
- Added optional community XMLTV browsing, filtered imports and separate local generation. Per-source history and availability accompany priority, refresh and time corrections.
- Fill schedule gaps by time range. Search, preview and assign a specific source or prefer it over provider listings. Preserve source assignments in version sharing and backups.
- Added filtered coverage, bulk approval of strong suggestions and individual review of ambiguous or previously approved matches.

## 1.0.0-alpha.3.1

- Preview invalid names with their original and proposed text, an explanation and an errors-only filter.
- Count valid, unchanged and skipped rows separately. Apply and undo the valid batch while preserving skipped names and existing aliases.

## 1.0.0-alpha.3

- Added a full-window playlist editor with paged selection, bulk visibility, renaming, local group moves and before-and-after previews.
- Added prefix, quality and codec cleanup, case formatting, literal and regex replacements, and reusable rules for newly imported channels.
- Preserved provider data and added 20 levels of persistent undo and redo. Portable backups now include local moves and rules.

## 1.0.0-alpha.2

- Added manual and bulk grouping, permanent suggestion exclusions, undo, version selection in the library and optional guide copying.
- Added Balanced ranking and editable fallback permissions alongside preferred streams.
- Added per-channel RAM buffer learning, gradual reductions, timestamp handling and recovery history with retry outcomes.
- Included version exclusions in portable backups. Buffer history stays local.

## 1.0.0-alpha.1

- Request desktop idle inhibition while watching and release it when playback pauses, stops or closes.
- Add live playback graphs to Stream Information and space out the full-screen EPG controls.
- Reduce redundant library queries, artwork downloads and guide reads. Add a repeatable benchmark through 500,000 synthetic channels.

## 0.9.0

- Added independent providers and guides, local migration and a unified library.
- Added version ranking, reversible grouping, guide coverage and bulk guide matching.
- Added series rules, disk limits, recording protection and opt-in watched file cleanup.
- Extended portable settings with verified scheduled backups, restore preview and optional logo thumbnails.
- Added local resource and stability measurements, collapsible navigation, recent activity and compact playback.

## 0.8.0

- Added live recording, guide schedules, repeat and padding conflict checks, local playback and a recording library.
- Added RAM clip export, custom seek steps, hover timestamps and capacity estimates.
- Added named favourite lists with independent order, icons, colours and guides.
- Added opt-in picture and audio monitoring with a local recovery history.
- Added KDE tray controls, optional login launch and recording safeguards.
- Added a full-screen channel browser, number entry, volume overlay and sleep timer.

## 0.7.0

- Added RAM-only timeshift with seek controls, configurable windows and a packet memory budget.
- Added searchable and reassignable shortcuts, conflict detection and reset.
- Added drag ordering, multi-channel moves, numbers and favourite pinning.
- Added guide discovery, description search, favourite titles and adjustable reminders.
- Added logo management and switched downloaded artwork to RAM by default.
- Added passive quality history and measured stream comparisons.
- Added sidebar settings, themes, scaling, toolbar visibility and layout memory.

## 0.6.0

- Added resizable picture-in-picture with Plasma keep-above support and session continuity.
- Added playback profiles, adaptive buffering and track selection.
- Expanded stream information with more padding, audio details and live performance.
- Prevented accidental restarts and added deliberate restart, switch delay, Stop confirmation, group recall and full-screen recent channels.
- Added subscription status, update timestamps and optional expiry reminders.
- Added local diagnostics with history graphs and private report export.

## 0.5.0

- Added approved alternative streams with priority ordering, configurable switching thresholds and provider checks.
- Added local playback health, interruption and bitrate statistics.
- Added guide details, programme artwork, category colours, reminder notifications, station matching, time shifts and guide search.
- Added reusable quality, country, language and keyword filters, multi-selection and bulk actions.
- Added change reports and notifications for playlist refreshes.
- Separated scrollbars from row actions and added display presets, context menus, page navigation and a playing-channel shortcut.

## 0.4.1

- Added inline name editing on channel and group rows, including the TV guide.
- Added one-click hiding for channels and provider groups with a ten-second undo action.

## 0.4.0

- Added a live statistics overlay with decoder, bitrate, buffering and recovery details.
- Added full-screen programme information, auto-hiding controls, quick favourites and channel shortcuts.
- Added playlist aliases, drag-and-drop group ordering, duplicate review, persistent hide rules and filtered M3U export.
- Added portable settings backup and restore, with automatic snapshots before upgrades and restores.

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
