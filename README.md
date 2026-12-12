# flutter-toolkit

Project-agnostic companion CLI + web UI for Flutter apps. One install, any
project - multi-flavor or single-flavor, web / Android / iOS (desktop optional).

## Features
- **Build** web / APK / AAB / iOS / IPA / desktop, flavor-aware. Web builds are
  always placed in `build/web_<flavor>/`; iOS archives are copied to
  `build/ios/archives/<flavor>.xcarchive` and can be opened in Xcode Organizer.
- **Clean** with a selective or full reset: Flutter / pub / Gradle / Swift Package
  Manager / CocoaPods. A Flutter SDK upgrade runs first and escalates to a full
  clean when the version really changed.
- **Analyze** - `flutter analyze`, `dart format`, `dart fix` (all, targeted
  `--code=...`, or one diagnostic at a time), code metrics.
- **Code generation** - Pigeon (stale-output detection, optional regeneration
  before builds), `build_runner`, and your own generators (`codegen.custom`).
- **Deploy** web builds via FTP / FTPS / SFTP (assets first, `index.html` last,
  remote backup before upload).
- **Backup** archives: zip, zip-aes (AES-256), 7z, tar.gz / bz2 / xz / zst / tar.
- **Info** - environment, devices, sizes, disk usage, Gradle settings,
  dependency health, Firebase status.
- **Queue** - chain commands and run them one after another.
- FastAPI + WebSocket web UI with live log streaming, **project switcher**,
  and **server restart** button.
- Multi-project registry (`~/.ftk/projects.yaml`).

## Install

**Run the installer from your Flutter project directory** (the one with the
`ftk.yaml`). One file, end-to-end: pip install + PATH + project register +
OS service install + auto-start + opens browser.

```bat
:: Windows cmd
cd C:\path\to\my-flutter-app
C:\path\to\flutter-toolkit\scripts\install.bat
```

```powershell
# Windows PowerShell
cd C:\path\to\my-flutter-app
powershell -ExecutionPolicy Bypass -File C:\path\to\flutter-toolkit\scripts\install.ps1
```

```bash
# macOS / Linux
cd /path/to/my-flutter-app
bash /path/to/flutter-toolkit/scripts/install.sh
```

The installer registers a logon-trigger service (Windows scheduled task /
macOS LaunchAgent / Linux systemd-user) so the web UI is up at every login
without touching a terminal. If the server does not answer after the install,
the script prints the service state and the log tail - see INSTALL.md,
"Troubleshooting".

If you only want the toolkit without autostart, run the installer from any
directory that has no `ftk.yaml` - it stops cleanly after `pip install`.

## Configuration

Each project has an `ftk.yaml` at its root. Every section is optional.

| Example                          | Use it for                                              |
|----------------------------------|---------------------------------------------------------|
| `examples/ftk.minimal.yaml`      | the smallest working file                               |
| `examples/ftk.noflavor.yaml`     | a single-flavor app                                     |
| `examples/ftk.android-bridge.yaml` | Android-only app with a Pigeon bridge                 |
| `examples/ftk.many-flavors.yaml` | white-label app: many flavors, web + Android + iOS      |
| `examples/ftk.full.yaml`         | every section, documented inline                        |

Omitting sections hides UI affordances:
- no `flavors:` -> every flavor picker disappears
- no `integrations.deploy` -> Deploy tab hidden
- no `integrations.sonar` -> Sonar tab hidden
- no `integrations.backup` -> Backup tab hidden
- no pigeon input and no `build_runner` -> Code Generation tab disabled

**Do not commit real passwords.** Use `password_env` (backup, deploy) and set
the variables in your OS - see INSTALL.md, "Secrets".

## Multi-project registry

```bash
ftk projects add /path/to/app1 --id app1
ftk projects add /path/to/app2 --id app2
ftk projects list
ftk projects remove myapp
ftk --project app2 build --web -f alpha
```

Flavor options (`-f`) exist only for projects that define `flavors:`. When
>=2 projects are registered, the web UI shows a project-switcher dropdown.

## Scripts

Everything automated lives in `scripts/`. Three lifecycles, one file each:

- `install.*` - install package + (when run from a project) install OS
  service + start it + open browser.
- `reset.*` - restart the OS service in place.
- `uninstall.*` - remove OS service + kill listener + pip-uninstall +
  clean PATH + optionally wipe `~/.ftk`.

See `INSTALL.md` for the full install / config / uninstall walkthrough.

## License

MIT - see `LICENSE`.