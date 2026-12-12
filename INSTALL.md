# Installing flutter-toolkit

`flutter-toolkit` ships as a Python package (`ftk`) with a CLI and a web UI.
One command installs everything - package, all optional extras, and `ftk` on
your `PATH`.

---

## 1. Prerequisites

- **Python 3.10+** - [python.org](https://www.python.org/downloads/) on Windows
  (tick **Add python.exe to PATH**), `brew install python` on macOS,
  `sudo apt install python3 python3-pip` on Debian/Ubuntu.
- **Flutter SDK** - needed by `build`, `clean`, `test`, `info`, `analyze`.
- Optional: Xcode (iOS builds, macOS only), Firebase CLI (`info --firebase`,
  Crashlytics symbols).

---

## 2. Install - one command, end-to-end

**Run the installer from your Flutter project directory**, not from the
toolkit repo. It picks up the `ftk.yaml` in your cwd, registers the project,
installs the OS service that auto-starts the web UI at every login, and opens
the browser.

| OS                       | Command                                                                                                |
|--------------------------|--------------------------------------------------------------------------------------------------------|
| **Windows (cmd)**        | `cd C:\path\to\my-flutter-app` then `C:\path\to\flutter-toolkit\scripts\install.bat`                  |
| **Windows (PowerShell)** | `cd C:\path\to\my-flutter-app` then `powershell -ExecutionPolicy Bypass -File C:\path\to\flutter-toolkit\scripts\install.ps1` |
| **macOS**                | `cd /path/to/my-flutter-app` then `bash /path/to/flutter-toolkit/scripts/install.sh`                  |
| **Linux**                | `cd /path/to/my-flutter-app` then `bash /path/to/flutter-toolkit/scripts/install.sh`                  |

The installer:

1. Finds a suitable Python.
2. Runs `python -m pip install -e ".[all]"` from the toolkit repo.
3. Adds the Python `Scripts`/`bin` directory to your user `PATH` (persistent).
4. Verifies `ftk --version`.
5. **If `ftk.yaml` exists in the cwd**: registers the project and installs an
   OS-level service that runs `ftk server` automatically at every login.
   - Windows -> scheduled task `FlutterToolkitServer` (logon trigger, VBS wrapper).
   - macOS   -> `~/Library/LaunchAgents/com.flutter-toolkit.server.plist`
     (`launchctl bootstrap`, logs in `~/Library/Logs/flutter-toolkit/server.log`).
   - Linux   -> `~/.config/systemd/user/flutter-toolkit.service`.
6. Starts the service and opens `http://127.0.0.1:8742`. If the server does not
   answer within ~10 s the script prints the service state and the log tail
   and exits with an error - see "Troubleshooting".

If you only need the toolkit without autostart, run the installer from a
directory that has no `ftk.yaml` - it stops cleanly after step 4.

After install, open a **NEW** terminal (so the updated `PATH` is active):

```bash
ftk --version
ftk --help
```

If `ftk` still isn't found, `python -m ftk` (Windows) / `python3 -m ftk`
(macOS/Linux) works identically.

> The service freezes the `PATH` of the shell that ran the installer. If you
> later move or add Flutter / Java / Android SDK, re-run the installer.

---

## 3. Adding a second project (no reinstall needed)

Re-run the installer from the new project directory:

```bash
# macOS / Linux
cd /path/to/other-flutter-app
bash /path/to/flutter-toolkit/scripts/install.sh

# Windows (cmd)
cd C:\path\to\other-flutter-app
C:\path\to\flutter-toolkit\scripts\install.bat
```

It detects the installed service, registers the new project and restarts the
service. Alternatively:

```bash
ftk projects add /path/to/other-flutter-app
bash scripts/reset.sh          # macOS / Linux
scripts\reset.bat              # Windows
```

---

## 4. Managing projects

```bash
ftk projects list                             # show all registered projects
ftk projects add /path/to/my-flutter-app      # register a project
ftk projects add /path/to/app --id myapp      # register with a custom id
ftk projects remove myapp                     # remove a project from the registry
ftk --project other build --apk               # run a command against a specific project
```

The registry lives at `~/.ftk/projects.yaml` (override with `FTK_HOME`). The
**project-switcher dropdown** in the web UI header lists all registered
projects.

Without `--project`, `ftk` uses the project of the current directory, or the
**last active registered project**. `-f/--flavor` exists only for projects
that define `flavors:` - on a flavor-less project it is "unrecognized".

---

## 5. Point it at a Flutter project

```bash
cd /path/to/my-flutter-app
ftk init                     # create a minimal ftk.yaml
ftk init --with-flavors      # include a multi-flavor sample
```

Examples: `examples/ftk.minimal.yaml`, `ftk.noflavor.yaml`,
`ftk.android-bridge.yaml`, `ftk.many-flavors.yaml`, `ftk.full.yaml` (every
section documented inline).

| Section                    | What it does                                                     |
|----------------------------|------------------------------------------------------------------|
| `project`                  | Id and display name                                              |
| `languages`                | Locale list for `ftk translations`                               |
| `paths`                    | Where `lib/`, translations, entry points, web files live         |
| `build`                    | Default mode, obfuscation toggle, desktop targets                |
| `commands`                 | Show/hide individual commands in the UI + CLI                    |
| `platforms`                | Platforms the project ships; the rest is greyed out              |
| `flavors`, `default_flavor`| Per-flavor iOS plist, web prefix, icon colors                    |
| `codegen`                  | `pigeon` inputs, `auto_before_build`, `custom` generators        |
| `analyze`                  | `fix_codes` shortcuts for `dart fix --code=...` (replaces defaults) |
| `integrations.server`      | Host/port/log dir/notes file of the web UI                       |
| `integrations.sonar`       | Scanner command + extra args. Omit -> Sonar tab hidden           |
| `integrations.backup`      | Format, `password_env` / `password`, output dir. Omit -> hidden  |
| `integrations.deploy`      | FTP/FTPS/SFTP target per flavor. Omit -> Deploy tab hidden       |
| `integrations.crashlytics` | Firebase app ids for symbol upload (experimental)                |

### Code generation

`build_runner` appears automatically when `pubspec.yaml` has it. Pigeon inputs
are `pigeons/*.dart` or the list in `codegen.pigeon`. Any other generator goes
into `codegen.custom` - a name and a command (a string, or a list when an
argument contains spaces). `flutter` and `dart` are resolved to your SDK:

```yaml
codegen:
  pigeon: [pigeons/api.dart]
  auto_before_build: true          # regenerate stale pigeon output before every build
  custom:
    l10n: flutter gen-l10n
    icons: [dart, run, flutter_launcher_icons]
```

No selection in the UI = every available generator runs (pigeon, build_runner
build, then the custom ones).

---

## 6. The web UI

If you ran the installer from a project directory, the server runs in the
background and `http://127.0.0.1:8742` opens automatically. To start it manually:

```bash
cd /path/to/my-flutter-app
ftk server                  # http://127.0.0.1:8742
ftk server --port 9000
ftk server --host 0.0.0.0   # expose to LAN (plain http: some browser features are limited)
ftk --project myapp server  # explicit project
```

Closing the browser tab (or losing the connection) **stops the running
command**, including a running queue. Use the "Keep awake" button for long runs.

---

## 7. Maintenance scripts

All live in `scripts/`:

| File                                          | What it does                                                                                            |
|-----------------------------------------------|---------------------------------------------------------------------------------------------------------|
| `install.bat` / `.ps1` / `.sh` / `.command`   | Install package + (when run from a project) install OS service + start it; fast-path restarts if already installed |
| `reset.bat` / `.sh`                           | Restart the OS service (Windows scheduled task / macOS LaunchAgent / Linux systemd-user); HTTP fallback |
| `uninstall.bat` / `.sh`                       | Remove the OS service, kill the listening process, pip-uninstall, clean PATH, optionally wipe `~/.ftk`  |

---

## 8. First commands to try

```bash
ftk info --env            # Flutter/Dart versions, SDK paths
ftk info --gradle         # Gradle / AGP / heap / cache settings
ftk info --deps-health    # major / minor / discontinued dependencies
ftk clean --dry-run       # preview a full reset
ftk clean --flutter-upgrade   # SDK first; a changed SDK escalates to a full clean
ftk analyze --fix-each    # apply dart fix one diagnostic at a time
ftk build --apk           # APK for the default flavor
ftk build --web -f alpha beta
ftk codegen               # pigeon + build_runner + custom generators
ftk run                   # interactive menu
```

Short aliases: `b`=build, `c`=clean, `i`=info, `a`=analyze, `t`=translations,
`te`=test, `ic`=icons, `u`=unused, `d`=deploy, `bk`=backup, `s`=sonar,
`srv`=server, `proj`/`ls`=projects, `h`=help.

---

## 9. iOS builds (macOS)

1. `ftk.yaml`: `platforms.ios: true` and your `flavors:`.
2. Web UI -> **Build**: tick **IPA**, tick the flavors (the "All" button ticks
   them all; with none ticked only the default flavor is built), keep
   **iOS: open archive in Xcode** ticked - or just use the **IPA + Xcode**
   preset. With no build type ticked, *every* type is built.
   CLI: `ftk build --ipa -f all --open-archive`.
3. For every flavor `flutter build ipa --release -t lib/main.dart --flavor X`
   runs, the archive is copied to `build/ios/archives/<flavor>.xcarchive` and
   that copy is opened in Xcode Organizer (so the next flavor cannot overwrite
   what Xcode is reading). Upload from the Organizer: *Distribute App*.
4. If the IPA export fails but the archive exists, the archive is still kept
   and opened.

Notes: builds run with stdin closed (pasted lines are never swallowed by
flutter/xcodebuild). The first codesign from a background service may ask for
keychain access - choose *Always Allow*. `ios/config/<dir>/GoogleService-Info.plist`
is optional: when missing, `ios/Runner/GoogleService-Info.plist` is left as is.

---

## 10. Secrets

Never commit passwords. `integrations.backup.password_env` and
`integrations.deploy[].password_env` name an environment variable that wins over
the plain `password` field.

- **Windows**: `setx MYAPP_BACKUP_PASSWORD "..."`, then sign out/in (the
  scheduled task starts at logon) or restart the task.
- **macOS**: the server is started by launchd and does **not** see variables
  exported in `~/.zshrc`. Use `launchctl setenv MYAPP_BACKUP_PASSWORD "..."`
  (lost on reboot) before restarting the service, or add the variable to
  `EnvironmentVariables` in the LaunchAgent plist (re-running the installer
  rewrites the plist).
- **Linux**: `Environment=` lines in the systemd unit.

---

## 11. Web hosting: cache headers

A Flutter web build reuses the same file names with new content on every
build (`main.dart.js`, `flutter_bootstrap.js`, `assets/fonts/MaterialIcons-Regular.otf`,
`assets/AssetManifest.*` ...). With long `max-age` headers, browsers keep the
old files - typical symptom: **new icons are missing**. Check what the server
really sends:

```bash
curl -sI https://example.com/app/assets/fonts/MaterialIcons-Regular.otf | grep -i -E "cache-control|expires|etag"
```

Put this block at the **end** of the app's `.htaccess` (Apache 2.4). `<If>`
sections are merged last, so they beat every earlier `Files` / `FilesMatch`
rule regardless of order:

```apache
<IfModule mod_headers.c>
    <If "%{REQUEST_URI} =~ m#/assets/# || %{REQUEST_URI} =~ m#/(index[.]html|flutter_bootstrap[.]js|flutter[.]js|flutter_service_worker[.]js|firebase-messaging-sw[.]js|manifest[.]json|version[.]json|main[.]dart[.](js|mjs|wasm))$# || %{REQUEST_URI} =~ m#/$#">
        Header unset Cache-Control
        Header unset Expires
        Header unset Pragma
        Header set Cache-Control "no-cache"
    </If>
</IfModule>
```

`no-cache` does not mean "never cache": the browser revalidates with the ETag
and gets a cheap `304`. `ftk deploy` uploads assets first and `index.html` last,
and `ftk build --web` warns when the icon font changed between builds.

Visitors who already hold a copy cached with a long `max-age` will not
revalidate. A one-off fix: send `Clear-Site-Data: "cache"` on `index.html`
(Chrome/Firefox; never add `"storage"` - it removes logins) for a few weeks,
then remove it - while present it empties the HTTP cache on every page load:

```apache
<IfModule mod_headers.c>
    <If "%{REQUEST_URI} =~ m#/index[.]html$# || %{REQUEST_URI} =~ m#/$#">
        Header always set Clear-Site-Data "\"cache\""
    </If>
</IfModule>
```

---

## 12. Troubleshooting

| Symptom                                                | Fix                                                                  |
|--------------------------------------------------------|----------------------------------------------------------------------|
| `ftk: command not found` after install                 | Open a **new terminal** - `PATH` changes only apply to new shells    |
| `ftk: command not found` in a new terminal             | Run `python -m ftk` / `python3 -m ftk`                               |
| `externally-managed-environment` on macOS/Linux        | `install.sh` handles it with `--user --break-system-packages`        |
| `ftk build: unrecognized arguments: -f x`              | The active project has no `flavors:`; pick the project: `ftk --project <id> build -f x` |
| `Command 'deploy' is disabled in ftk.yaml`             | Add an `integrations.deploy:` block, or set `commands.deploy: true`  |
| Server port already in use                             | `ftk server --port 8743`, or run `scripts/reset.*`                   |
| `Unknown project id: 'foo'`                            | `ftk projects add /path --id foo`                                    |
| `/api/config` returns 500                              | Run `python -c "from ftk.config import load_config; from ftk.server.commands_config import build; build(load_config('.'))"` to see the traceback |
| Double-clicking `install.command` opens a text editor  | Finder -> right-click -> Open With -> Terminal                       |
| macOS: "undefined developer" in Login Items            | Cosmetic - the binary is not Apple-signed. The installer removes the quarantine flag |

### macOS: the installer finishes but the server is not running

The installer now prints the service state and the log tail. By hand:

```bash
launchctl print gui/$(id -u)/com.flutter-toolkit.server | grep -E "state|pid|last exit code|runs"
launchctl print-disabled gui/$(id -u) | grep flutter-toolkit
tail -n 30 ~/Library/Logs/flutter-toolkit/server.log
```

| What you see                                   | Cause / fix                                                                                   |
|------------------------------------------------|-----------------------------------------------------------------------------------------------|
| `last exit code = 78`, "Operation not permitted" | macOS privacy (TCC) blocks `~/Documents`, `~/Desktop`, `~/Downloads`, iCloud for background jobs. Keep projects elsewhere (e.g. `~/dev`) or grant Full Disk Access to the real Python binary (`python3 -c "import os,sys;print(os.path.realpath(sys.executable))"`) |
| `"com.flutter-toolkit.server" => disabled`     | `launchctl enable gui/$(id -u)/com.flutter-toolkit.server`, then re-run the installer           |
| `Bootstrap failed: 5: Input/output error`      | Right after `bootout`; the installer retries. Run `scripts/reset.sh` once more                 |
| `Flutter not found` inside the UI              | The plist froze an old `PATH`; re-run the installer from a shell where `flutter` works         |

---

## 13. Uninstall

```bat
scripts\uninstall.bat     rem Windows
```

```bash
bash scripts/uninstall.sh   # macOS/Linux
```

The script removes the pip package, cleans the PATH entry it added, and
offers to wipe `~/.ftk` (the project registry).