# Contributing to Relay IPTV

Start with the [architecture](ARCHITECTURE.md) and [local test workflow](DEVELOPMENT.md). Use a short branch and keep unrelated changes separate so playback regressions can be isolated.

## Reporting a problem

Include the Relay version, installation method, desktop session, display scale, expected behaviour and steps that reproduce it. Say whether a local test channel also fails. For playback issues, include approximate elapsed time, buffer level and whether audio or video continued. For a layout issue, identify the theme and window size.

Remove personal information from screenshots. Follow the [private reporting policy](SECURITY.md) for sensitive problems.

## Making a change

- Put reusable decisions in small functions that can be tested without a window. Keep GTK updates on the main loop. In delayed callbacks, confirm that the request still belongs to the current view or player.
- Give new modules a purpose statement. For important functions, document units, return values, resource ownership and error behaviour where these are easy to misread. Comment the reason for a constraint next to the code that enforces it.
- Preserve the one-live-stream contract. Avoid starting an additional channel for preview, diagnostics, recording or retry.
- For persistent changes, check the [database reference](DATABASE.md). Include migration and portable backup tests where applicable. Exercise old profiles as well as new ones.
- Use synthetic data and a regression test that fails on the previous behaviour. UI changes should include scale and theme checks. Keep generated media, database files and binaries out of the change.
- Use the GPL-3.0-or-later SPDX identifier for new project source. Submit only material you have permission to contribute under the project licence.

## Before review

Run the offline suite and `git diff --check`. Inspect staged files for private material. In the review description, explain the user-visible effect, tests run, remaining gaps and how to revert any data changes. Update HELP.md for troubleshooting changes and CHANGELOG.md for release notes.
