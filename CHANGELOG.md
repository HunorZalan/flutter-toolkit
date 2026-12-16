# Changelog

All notable changes to this project are documented in this file.

The format loosely follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- `ftk icons --variant NAME` (`-v`): generates the usual icon set from
  `<source>_NAME.png` (for example `tool/icons/ddi_holiday.png`) into the usual
  places, for a seasonal release; run `ftk icons` again to go back. Missing
  variant images are an error rather than a silent fallback to the normal
  logo. The web UI offers it as "Holiday icons" under Options.

### Changed
- Icons stand on the logo's own background, edge to edge. A logo drawn on a
  background keeps it; a badge (a coloured disc on transparency) gets the
  disc's colour, so iOS, Android and installed web apps show that colour to
  the edges instead of a disc on a white square, which iOS 18+ turns black in
  dark mode. `adaptive_bg` is now used only for a logo with no background of
  its own (transparent, not a badge), on every platform; before, Android put
  it around logos that bring their own white.
- Android: adaptive foregrounds are drawn at the layer's real size (108dp,
  432px at xxxhdpi) instead of 48dp stretched 2.25x, and logos are scaled to
  stay inside the 66dp safe circle (text at the bottom of a logo was cut by
  round masks). A monochrome layer is added for Android 13+ themed icons,
  except for logos that are already a whole icon.
- Android notification icons are the logo's own white shape (a logo on white
  used to come out as a white square).
- Web: icons keep their proportions (non-square logos were stretched);
  apple-touch sizes are opaque (iOS put transparent ones on black); maskable
  icons have the background and keep the logo in the safe zone.
- Logos are scaled up as well as down: a 512px source sat at half size in the
  1024px App Store icon.

### Fixed
- `ftk icons` stopped at its first line with `AttributeError: 'IconTarget'
  object has no attribute 'name'`: the targets carry `label`, not `name`.

## [1.0.0] - 2026-05-06

Initial standalone release, ported from the project internal toolkit.

### Added
- `ftk` CLI with `clean`, `build`, `info`, `analyze`, `test`, `icons`,
  `unused`, `translations`, `deploy`, `backup`, `sonar`, `run`, `init`,
  `projects`, `server`, and `help` sub-commands.
- Multi-project registry at `~/.ftk/projects.yaml` with `--project` / `--root`
  global flags and `FTK_HOME` / `FTK_PROJECT` / `FTK_PROJECT_ROOT` env vars.
- FastAPI + WebSocket web UI with streaming output and prompt handling.
- YAML-driven per-project configuration (`ftk.yaml`). Missing `flavors:`
  hides all flavor UI; missing integration sections disable the matching
  command in the UI but keep the tab visible.
- Optional dependencies via pip extras: `icons`, `backup`, `deploy`, `all`,
  `dev`.
- Cross-platform launcher scripts and install/uninstall/restart service
  helpers for Windows (schtasks) and Linux (systemd --user).
