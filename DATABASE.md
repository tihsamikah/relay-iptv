# Relay IPTV storage reference

The user data root is `$XDG_DATA_HOME/relay-iptv`, falling back to `~/.local/share/relay-iptv`. Importing library.py creates the directory. Set the environment before importing any application module in a test. All databases and rollback copies are private.

## Which file owns a change?

| File | Purpose | Writer |
| --- | --- | --- |
| settings.db | User choices, edits, channel relationships, schedules and local history | library.settings creates the schema. Feature modules update it. |
| feed-KIND-HASH.db | Latest accepted source snapshot. KIND is channels or guide. HASH comes from the source reference. | library.build via catalog.refresh |
| channels.db | Indexed combined library for enabled sources | catalog.merge_channels |
| guide.db | Merged programme intervals and station metadata | epg.merge |

A refresh reads records in batches of 5,000. A temporary database beside the destination allows a same-filesystem replacement after commit. Reduced durability settings apply to throwaway builds. Keep normal durability on user settings.

A failed source can retain its previous snapshot while other sources succeed. If publication raises, catalog.refresh restores earlier files using its temporary hard links. Replacements are atomic **per file**. A process crash can still interrupt a multi-file refresh.

## Channel identity

`ch.k` is the application channel key. `ch.id` is a guide station identifier that multiple channels can share. `ch.provider` is the feed reference. A provider URL, display name and SQLite row number are all unsuitable as cross-database join keys.

The primary feed keeps its original keys. Additional feeds derive keys using the provider reference and source key. An M3U URL change can generate a new source key. Preserve the primary reference when migrating older libraries. A rename changes the local alias while the original name remains available.

| settings.db tables | Relationship |
| --- | --- |
| prefs | JSON values by key. Examples include options, catalog, policy/REF, track_defaults, subtitle/KEY, record_schedule, archive and session_open. |
| fav, recent, favsets, favitems | Basic favourites and recent channels by k. Named sets use name and k with per-set rank. |
| collections, members, labels, aliases, hidden, excluded, ordering, rules | Group membership, display overrides, visibility and ordering. |
| placements, edit_rules, edit_history | Local group placement, reusable edits and undo history. |
| numbers, positions, artwork | Local channel numbers, ordering and artwork paths. |
| folded_channels, version_exclusions, alternatives | Preferred versions, grouping exceptions and fallback channels. |
| matches, guide_links, reminders | Station mapping and offset, source preference and shared assignments, programme reminders. |
| quality, health, buffer_memory, seen_video, filters | Local measurements, learned targets, observed formats and saved views. |

These relationships are maintained by the application. A channel can disappear on refresh and later return. Avoid deleting user preferences just because a source is temporarily unavailable.

## Reading the guide

Programme rows cover half-open intervals [start, stop) in Unix seconds. Source shift and per-channel offset are expressed in minutes. Convert each once. Local calendar presentation and repeat scheduling use local wall time.

- `info` records path, total and load time. Treat the path as sensitive.
- `epg` stores the merged schedule. The timings index starts with station ID and start time. The first feed supplies the preferred intervals. Later feeds may cover gaps, including parts of overlapping shows.
- `raw` is a view for one source and a separate table for multiple sources. It retains source-specific intervals after source shift and retention filtering, before gap filling.
- `stations`, `origins` and `language_tags` support matching. A suggestion requires a user decision. Use epg.resolve to reproduce the channel view with overrides.

### Read-only checks

Run against a closed test profile with the SQLite CLI. These queries return counts without URLs, titles or credentials.

```sh
root="${XDG_DATA_HOME:-$HOME/.local/share}/relay-iptv"
sqlite3 -readonly "$root/channels.db" 'SELECT count(*),count(DISTINCT k) FROM ch'
sqlite3 -readonly "$root/guide.db" 'SELECT count(DISTINCT id) FROM epg WHERE start > unixepoch()'
sqlite3 -readonly "$root/settings.db" 'PRAGMA quick_check'
```

## Upgrade and rollback

1.0 Stable retains the RC2 and RC3 schema. library.settings installs missing tables and indexes from library, epg, insights and playlist. catalog.bootstrap can adopt legacy databases. Adding a column to an existing table needs an explicit migration. Test the old shape, upgrade twice and exercise reversal.

A portable .relay backup contains selected settings and optional artwork. Check portable.py and bundle.py when adding fields. A rollback directory contains SQLite backups, a manifest and, for a full per-user snapshot, the application. Neither method copies recorded media or desktop keyring entries. See [recovery steps](DEVELOPMENT.md).
