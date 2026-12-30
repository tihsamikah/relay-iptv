# How Relay IPTV plays a channel

Start in `relay.py`. The `Relay` GTK application combines feature mixins. A call such as `self.before_stream` resolves to `Connections` in `connections.py`. The main window owns one live `Player`. Picture in picture reuses it.

## From click to picture

1. **Select.** `Relay.play` receives a channel row. The first five fields are key, display name, group, station ID and stream locator. Re-selecting a playing channel normally leaves it alone. An explicit restart can force a new tune. Recording guards run before switching.
2. **Resolve.** A delayed switch or keyring lookup carries the application request number. `resolved` drops stale replies. This lets a viewer step through channels quickly without a late lookup overriding the final choice. Xtream locators are resolved in memory. See [credential handling](SECURITY.md).
3. **Release.** `Player.play` stops the previous pipeline. `disconnect` waits for curl and FFmpeg to exit, records a monotonic release time for that provider and tells libmpv to stop. The guard runs again on reconnect. A player generation protects callbacks from an earlier connection attempt.
4. **Check the account.** The default policy allows one stream and waits up to two seconds for a recently released slot. Xtream checks use the lower of the configured and reported nonzero limits. Strict mode blocks unknown usage. A busy account may be rechecked once after two seconds. Plain M3U has no external device counter. A check cannot reserve a remote slot.
5. **Open.** `Player.open_stream` applies cache limits, language preferences and the channel subtitle override. `Pipeline` starts curl and FFmpeg. Only the first video stream and available audio and subtitle streams are mapped. FFmpeg copies codecs, drops corrupt packets and generates missing presentation timestamps where possible. Its one-second discontinuity threshold helps correct clock jumps in MPEG-TS. Missing footage cannot be recovered this way.

```text
provider → curl → pipe → FFmpeg → duplicate read descriptor → libmpv
                                                            ├─ audio output
                                                            ├─ GL render context → GtkGLArea
                                                            └─ packet cache → explicit recording
```

### Ownership at the Python/C boundary

| Resource | Owner and release point |
| --- | --- |
| Child processes | Pipeline closes unused pipe ends and kills and waits for children on teardown. A reader drains FFmpeg progress and warnings. |
| Duplicated read descriptor | After the call to video_load, Python must leave it alone. Immediate command rejection closes it in C. Accepted loads use libmpv's fdclose protocol. |
| Frame notification | The libmpv callback sets an atomic flag. GTK consumes it on a frame tick and schedules rendering on the GL thread. |
| Framebuffer | GTK owns the current framebuffer and viewport. The bridge restores both after rendering. |
| Video handle | Player.realize creates it. Player.destroy makes the context current before video_destroy removes the callback and frees the render context, client and wrapper. |

When editing `video.c`, check the matching ctypes declarations in `playback.py`. A pointer return or argument with the wrong width can break a working build at runtime.

## Buffering and recovery

`tuning.py` stores time-window and memory choices by index. The default enables a five-minute window with a 1,024 MiB packet budget. Actual history depends on bitrate. With timeshift disabled the player still buffers for playback. The bridge aborts setup if it cannot disable the disk cache. The process also needs memory for decoded frames, GTK, SQLite and other work. The packet budget is no guarantee about total memory or operating-system swap.

`seek_range` uses the currently reported seekable interval. Go Live reserves the forward buffer so playback can continue. A paused position may advance when the rolling cache fills. Recording explicitly writes media to disk.

`Player.tick` polls once a second. A timestamp warning alone is insufficient evidence of a freeze. The player checks picture progress, remaining cache and process state. Optional signal checks can flag sustained black, still or silent content. A genuine still scene can trigger them.

On interruption, the recorder and recovery policy can take over. Otherwise, automatic reconnect waits 2, 4 and 8 seconds. Sixty healthy polls clear the retry count. `session_stats.py` retains sampled totals across retries and starts over on a fresh tune. A pause is excluded. `idle.py` releases a late inhibitor reply if playback has already stopped.

## Library and recording work

- `providers.py` runs imports in a worker. `catalog.py` publishes snapshots. `library.query` returns a 60-channel page. A view version cancels outdated SQLite work and guards GTK rendering. Use `widgets.later` to return UI changes to the main loop.
- `epg.py` fills uncovered intervals from lower-priority listings. Manual assignments can select a source and apply a correction. Check the [database reference](DATABASE.md) before changing how keys or offsets work.
- `planner.plan` expands local repeats, orders by priority and then start time, and preserves queue order for ties. Active captures take precedence. `recorder.py` requests a dump of the existing cache. Check final file status separately from command acceptance.
- Closing to the tray can leave scheduled jobs running. A full exit warns about imminent jobs and waits for finalisation or library updates. The next launch checks the previous session marker before autoplay.

Use the [development guide](DEVELOPMENT.md) to reproduce a problem without a provider account.

## Playback surfaces in 1.1

The optional Transition in experience.py samples presentation time and captures a transient paintable of the GL area when progress stops. A fresh render and advancing presentation time trigger the fade. The overlay does not change demuxed packets. The guide reuses Schedule in tvguide.py and disconnects its refresh timer on dismissal. Drop observations are bounded in memory and sampled separately from the long-term quality database.

media_keys.py registers a player only on the local session bus when enabled. It supports transport commands on the existing player and rejects OpenUri. Do not include stream addresses in MPRIS metadata.
