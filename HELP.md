# Troubleshooting

## Frame drops and playback recovery
Press I for Frame diagnostics. A sustained pattern means three or more positive samples in the last four seconds. The timestamp records when the counter changed between polls. Active and Background describe focus. A background window can still be visible. The decoder and output counters cannot identify which device caused a problem.

Try Reset drops and watch for a minute without moving the window. Compare with a minute spent minimised. A stall during an interrupted stream may leave a partial recording. Settings → Playback → Smooth recovery only changes the viewing experience.

## Desktop controls
Enable Desktop media keys in Settings → Desktop for local Play, Pause, Stop, Next, Previous and volume control. If another player receives the keys, select Relay IPTV in the desktop media widget. Keyboard shortcuts inside the player remain independent.

## Subtitles
Press S to toggle subtitles on this channel. In Settings → Playback → Subtitles and preferred languages, select Use default to follow the global switch. Some streams have no subtitle tracks.

## Missing future programmes
In Guide coverage, choose Current only. Check the last successful update and refresh the affected source. If a refresh succeeds and future listings are still missing, check the source schedule and channel mapping.

## Frozen video or buffering
Press I while watching to inspect the buffer, bitrate and dropped frames. If the buffer repeatedly empties, try Maximum stability under Settings → Playback. Check the provider limit before restarting. Diagnostics lists recent interruption types. A timestamp warning with smooth playback needs no action.

## Connection blocked
Open Providers → Limits. A single-stream account must release the previous connection before reconnecting. Stop other devices and allow the provider time to update its counter. Xtream credentials use the desktop keyring. Unlock it or sign in again if prompted.

## Audio, decoder or a black screen
Check mute and the selected audio track. Try Software decoding under Settings → Playback to isolate a driver issue. Health check lists MPV backends separately from the active decoder. A listed backend alone does not prove hardware decoding is in use.

## The guide ends after the current programme
Open Providers → XMLTV guides. Check the primary source’s remaining coverage and click Refresh on that source if necessary. A secondary source can have more days of data without matching your channels. Set a nonzero refresh interval under Manage to allow automatic downloads while Relay IPTV is running. Settings → General controls early refreshes. A failed download retains the last good guide. If the guide is still short after a successful download, review station assignments and provider coverage.

## Returning to the channel list
Click Library at the top of the list to clear both searches and return to all providers. Click the provider name to clear the filters within that provider. Playback continues.

## Where did the update notes go?
Choose Help → Release history. The offline popup waits during playback or recording. Enable it for future upgrades in Settings → General.

## Missing channels or EPG listings
Check the selected provider and clear the search and filters. Review hidden groups and channels in Playlist tools. Open Providers → Guide coverage and inspect expired schedules. Right-click a channel → Assign EPG to check station and time corrections. External XMLTV imports are optional.

## Recording conflicts or incomplete files
Open Recordings → Calendar & conflicts and check priorities, padding and quota. Keep Relay open and your PC awake. Playback and recording share one stream. Check Settings → Recordings for retry limits. Partial files are kept separately, including after recovery.

## Display dims during playback
Check Application health while video is playing. Inhibition should be active while watching. It is released on pause, stop or exit. Relay does not change your permanent desktop power settings.

## Updates from GitHub
Checks are optional. Choose Stable only or Stable and prereleases under Help → Updates. Public update checks require Git and internet access. No GitHub login is needed. Relay reads version tags and release notes. It never downloads an installer in the background. Review the notes, quit Relay including the tray, then upgrade using your existing install method.

## Arch installation and removal
Run makepkg -s in the trusted source checkout and install the resulting local package using sudo pacman -U followed by its filename. Use relay-iptv --backup before a package upgrade. To switch from a script install, close Relay and run python manage_install.py --uninstall from the source tree first. This keeps settings. Remove the system package with sudo pacman -R relay-iptv. Remove a login autostart entry in Settings → Desktop before uninstalling.

## Per-user install and rollback
Quit Relay and run ./install.sh in the source folder. Keep the verified rollback directory printed by the installer. To restore both the previous per-user app and its databases, run python manage_install.py --rollback followed by that directory. A new safety copy is made first. For a Pacman installation, reinstall the previous trusted package and use relay-iptv --restore-data followed by the matching rollback directory before opening the app. Database rollback reverts subsequent edits and schedules. Recording files are untouched.

## Removing personal data
Uninstalling keeps your library. For a separate confirmed data removal, run python manage_install.py --purge-data from the source folder or relay-iptv --purge-data before removing the package. This clears local databases, logos, generated guides and built-in portable backups. Recordings, external backups, rollback folders and desktop keyring credentials remain. Review those locations separately if retiring the account.

## Reporting an issue
Open Diagnostics → Export report. The local JSON contains numeric measurements, recognised event names and version numbers. It omits playlist and guide names, addresses and credentials. Review the file before sharing. Never send your database or rollback copy as a diagnostics report.
