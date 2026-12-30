# Reporting and handling sensitive information

## Report privately

For this private repository, contact the owner through your existing private project channel. If GitHub shows **Security → Report a vulnerability**, you can use it for a confidential report. If neither route is available, request a private contact method without describing the vulnerability. Keep sensitive details out of issues, pull requests and commit messages.

Include the release, affected component, impact and minimal steps using invented data. Never submit a live account, playlist, recording or database. The maintainer should confirm the issue on an isolated profile, add a regression test and coordinate publication of the fix with the reporter.

## Know which files are sensitive

| Item | What to protect |
| --- | --- |
| Xtream login | The application retains the login in process memory and asks secret-tool to store it in the desktop keyring. A failed save can leave a session-only login. The account reference is an identifier. |
| M3U and XMLTV | Source paths, logos and stream URLs may embed credentials or tokens. They can appear in settings, feed snapshots and merged databases. |
| Exported M3U | Export resolves Xtream references into playable URLs. Treat the entire file like a password. |
| Portable backup | The allowlist excludes login secrets but settings, source labels, artwork and schedules may reveal personal information. |
| Rollback directory | Includes copies of local databases and may include the previous app. Keep it private. |
| Diagnostics | Export restricts fields to numeric samples, parsed versions and recognised events. Review even a filtered report before sharing. |

## Maintainer checks

Use HTTPS when available. Passing a URL to curl through standard input reduces exposure in process listings. It cannot hide an HTTP request from the network or a provider. Avoid logging raw subprocess messages, authentication responses, environment dumps and exception text containing URLs.

Test redaction with fake credentials in paths and query strings. Inspect the exported file and any error banners. Keep the keyring and provider API out of offline tests. Use release tags from the expected repository and review installation scripts before running them. A checksum checks file equality against a trusted value. Keep a trusted record of the release separately.

If a secret escapes, revoke or rotate it with the provider, replace affected exports and review copies and repository history. Removing a local installation leaves keyring entries, recordings and rollback folders behind.
