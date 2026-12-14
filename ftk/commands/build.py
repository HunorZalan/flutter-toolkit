"""Flavor-aware Flutter builder (web / apk / aab / ios / ipa / desktop)."""
from __future__ import annotations
import argparse
import glob
import hashlib
import json
import os
import shutil
import sys
import time
from dataclasses import dataclass
from functools import partial

from ftk import pigeon
from ftk.common import (
    C, find_flutter, header, ok, warn, err, info,
    run_cmd as _run_cmd, clear_flutter_lock, fmt_size, dart_cmd,
)
from ftk.config import ProjectConfig, FlavorConfig
from ftk.native import apple, crashlytics


def run_cmd(*args, **kwargs):
    """Builds never read stdin: a pasted/piped line must not be eaten by flutter/xcodebuild."""
    return _run_cmd(*args, no_stdin=True, **kwargs)


ALL_BUILD_TYPES = ("web", "apk", "aab", "ios", "ipa")
DESKTOP_BUILD_TYPES = ("windows", "macos", "linux")
ALL_PLATFORMS = (*ALL_BUILD_TYPES, *DESKTOP_BUILD_TYPES)
_GOOGLE_PLIST = "GoogleService-Info.plist"
_TYPE_SHORTCUTS = {
    "android": ("apk", "aab"),
    "ios_all": ("ios", "ipa"),
    "desktop": ("windows", "macos", "linux"),
}
_ANDROID_SYMBOLS = os.path.join("build", "app", "outputs", "symbols")
_IOS_SYMBOLS = os.path.join("build", "ios", "symbols")
_MAIN = "lib/main.dart"


@dataclass(frozen=True)
class _Ctx:
    """Everything a builder needs, so no builder takes 10 keyword arguments."""
    flutter: str
    cfg: ProjectConfig
    mode: str
    dry_run: bool
    verbose: bool
    no_obfuscate: bool
    open_archive: bool
    upload_symbols: bool
    extra: dict

    @property
    def root(self) -> str:
        return self.cfg.root


def _p(project_root: str, *parts: str) -> str:
    return os.path.join(project_root, *parts)


def _label(flavor: FlavorConfig | None) -> str:
    return flavor.name if flavor else "default"


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _check_platform_for_desktop(build_type: str) -> bool:
    platform_map = {"windows": ("win32",), "macos": ("darwin",), "linux": ("linux",)}
    required = platform_map.get(build_type, ())
    if sys.platform not in required:
        warn(f"{build_type} build requires {required[0] if required else '?'} - skipping on {sys.platform}.")
        return False
    return True


def _check_macos() -> bool:
    if sys.platform != "darwin":
        warn(f"iOS builds require macOS - skipping on {sys.platform}.")
        return False
    return True


def _copy_file(src, dst, label, *, dry_run: bool) -> bool:
    if dry_run:
        info(f"[dry-run] would copy: {label}")
        return True
    if not os.path.exists(src):
        err(f"Source not found: {src}")
        return False
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)
    ok(f"Copied: {label}")
    return True


def _copy_dir(src, dst, label, *, dry_run: bool) -> bool:
    if dry_run:
        info(f"[dry-run] would copy directory: {label}")
        return True
    if not os.path.isdir(src):
        err(f"Source directory not found: {src}")
        return False
    if os.path.exists(dst):
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    ok(f"Copied directory: {label}")
    return True


def _postbuild_copy_assets(src_dir, dst_dir, files, *, dry_run):
    all_ok = True
    for fname in files:
        src = os.path.join(src_dir, fname)
        dst = os.path.join(dst_dir, fname)
        if not os.path.exists(src):
            warn(f"{fname} not found in {src_dir}/ - skipping")
            continue
        if not _copy_file(src, dst, f"{fname} -> build/web/", dry_run=dry_run):
            all_ok = False
    return all_ok


def _postbuild_copy_icons(src_dir, dst_dir, web_assets_dir, *, dry_run):
    icons_src = os.path.join(src_dir, "icons")
    icons_dst = os.path.join(dst_dir, "icons")
    if not os.path.isdir(icons_src):
        warn(f"icons/ not found in {web_assets_dir}/ - skipping")
        return True
    return _copy_dir(icons_src, icons_dst, "icons/ -> build/web/icons/", dry_run=dry_run)


def _postbuild_web(flavor: FlavorConfig, *, cfg: ProjectConfig, dry_run: bool, default_flavor: str) -> bool:
    src_dir = _p(cfg.root, flavor.web_assets_dir)
    dst_dir = _p(cfg.root, "build", "web")
    if not os.path.isdir(src_dir):
        if flavor.name != default_flavor:
            err(f"Web assets directory not found: {src_dir}")
            return False
        info(f"Web assets dir not found ({flavor.web_assets_dir}) - skipping copy for default flavor.")
        return True
    if not dry_run and not os.path.isdir(dst_dir):
        err(f"Build output not found: {dst_dir} - did the build fail?")
        return False
    info(f"Post-build: replacing web assets from {flavor.web_assets_dir}/")
    files_ok = _postbuild_copy_assets(src_dir, dst_dir, cfg.paths.web_post_build_files, dry_run=dry_run)
    icons_ok = _postbuild_copy_icons(src_dir, dst_dir, flavor.web_assets_dir, dry_run=dry_run)
    all_ok = files_ok and icons_ok
    if all_ok:
        ok("Web post-build complete.")
    return all_ok


def _check_icon_font(project_root: str, key: str) -> None:
    """Warn when the (tree-shaken) MaterialIcons font changed: cached copies show missing icons."""
    font = os.path.join(project_root, "build", "web", "assets", "fonts", "MaterialIcons-Regular.otf")
    if not os.path.isfile(font):
        return
    with open(font, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()[:10]
    state = os.path.join(project_root, ".ftk", "icon_fonts.json")
    try:
        with open(state, encoding="utf-8") as f:
            seen = json.load(f)
    except (OSError, ValueError):
        seen = {}
    if seen.get(key) and seen[key] != digest:
        warn("MaterialIcons font changed since the last build (new/removed icons).")
        info("Browsers that cached the old font will show missing icons: the server must send")
        info("`Cache-Control: no-cache` for /assets/ and the entry files (see INSTALL.md, .htaccess).")
    seen[key] = digest
    os.makedirs(os.path.dirname(state), exist_ok=True)
    with open(state, "w", encoding="utf-8") as f:
        json.dump(seen, f)


def _rename_web_output(project_root, flavor_name, *, dry_run) -> bool:
    """build/web -> build/web_<flavor>. Always done for flavored builds, so `ftk deploy`
    can never pick up an older build/web_<flavor> left over from a previous run."""
    src = _p(project_root, "build", "web")
    dst = _p(project_root, "build", f"web_{flavor_name}")
    if dry_run:
        info(f"[dry-run] would rename: build/web/ -> build/web_{flavor_name}/")
        return True
    if not os.path.isdir(src):
        err("build/web not found - nothing to rename.")
        return False
    try:
        if os.path.exists(dst):
            shutil.rmtree(dst)
        os.rename(src, dst)
    except OSError as exc:
        err(f"Could not rename build/web -> build/web_{flavor_name}: {exc}")
        info("Close whatever holds files in build/ (Explorer, antivirus, a local server) and build again.")
        return False
    ok(f"Renamed: build/web/ -> build/web_{flavor_name}/")
    return True


def _copy_ios_plist(project_root, flavor, *, dry_run):
    """Copy the flavor's GoogleService-Info.plist. A missing source is NOT an error:
    many projects pick the plist in an Xcode build phase instead."""
    if not flavor:
        return True
    src = _p(project_root, flavor.ios_google_plist_dir, _GOOGLE_PLIST)
    if not os.path.exists(src):
        info(f"No {flavor.ios_google_plist_dir}/{_GOOGLE_PLIST} - ios/Runner/{_GOOGLE_PLIST} left as is.")
        return True
    dst = _p(project_root, "ios", "Runner", _GOOGLE_PLIST)
    return _copy_file(src, dst, f"{_GOOGLE_PLIST} -> ios/Runner/", dry_run=dry_run)


def _report_outputs(project_root: str, kind: str, started: float) -> None:
    pattern = (os.path.join(project_root, "build", "app", "outputs", "flutter-apk", "*.apk") if kind == "apk"
               else os.path.join(project_root, "build", "app", "outputs", "bundle", "*", "*.aab"))
    for f in sorted(glob.glob(pattern)):
        if os.path.getmtime(f) >= started:
            ok(f"{kind.upper()}: {os.path.relpath(f, project_root)}  ({fmt_size(os.path.getsize(f))})")


# ---------------------------------------------------------------------------
# Command assembly
# ---------------------------------------------------------------------------

def _common_args(ctx: _Ctx, flavor, kind: str, symbols: str | None = None,
                 release: bool | None = None) -> list[str]:
    """Flavor, obfuscation, verbose and per-type extras: identical for every builder."""
    args: list[str] = []
    if flavor:
        args += ["--flavor", flavor.name, f"--dart-define=FLAVOR={flavor.name}"]
    is_release = (ctx.mode == "release") if release is None else release
    if symbols and is_release and not ctx.no_obfuscate:
        args += ["--obfuscate", f"--split-debug-info={os.path.join(symbols, _label(flavor))}"]
    if ctx.verbose:
        args.append("--verbose")
    return [*args, *ctx.extra.get(kind, [])]


def _upload_symbols(ctx: _Ctx, flavor, platform: str, symbols: str, *, release: bool) -> bool:
    if not ctx.upload_symbols or ctx.no_obfuscate or not release:
        return True
    return crashlytics.upload(ctx.cfg, _label(flavor), platform,
                              os.path.join(ctx.root, symbols, _label(flavor)), dry_run=ctx.dry_run)


# ---------------------------------------------------------------------------
# Builders - each returns True / False, or None when skipped (not counted)
# ---------------------------------------------------------------------------

def _build_web(ctx: _Ctx, flavor):
    label = _label(flavor)
    header(f"Web build - {label}")
    cmd = [ctx.flutter, "build", "web", "--release"]
    if flavor:
        cmd += [f"--dart-define=FLAVOR={flavor.name}", f"--base-href={flavor.effective_web_base_href}"]
    cmd += ["-O4", "--strip-wasm", "--source-maps"]
    if ctx.verbose:
        cmd.append("--verbose")
    cmd += ctx.extra["web"]
    if not run_cmd(cmd, cwd=ctx.root, label=f"flutter build web ({label})", dry_run=ctx.dry_run):
        return False
    if flavor and not _postbuild_web(flavor, cfg=ctx.cfg, dry_run=ctx.dry_run,
                                     default_flavor=ctx.cfg.default_flavor):
        return False
    if not ctx.dry_run:
        _check_icon_font(ctx.root, key=f"web_{label}")
    if flavor:
        return _rename_web_output(ctx.root, flavor.name, dry_run=ctx.dry_run)
    return True


def _build_android(ctx: _Ctx, flavor, kind: str):
    header(f"Android {kind.upper()} ({ctx.mode}) - {_label(flavor)}")
    target = "apk" if kind == "apk" else "appbundle"
    cmd = [ctx.flutter, "build", target, f"--{ctx.mode}", "-t", _MAIN,
           *_common_args(ctx, flavor, kind, _ANDROID_SYMBOLS)]
    started = time.time()
    built = run_cmd(cmd, cwd=ctx.root, label=f"flutter build {target} --{ctx.mode}", dry_run=ctx.dry_run)
    if built and not ctx.dry_run:
        _report_outputs(ctx.root, kind, started)
    return built and _upload_symbols(ctx, flavor, "android", _ANDROID_SYMBOLS,
                                     release=ctx.mode == "release")


def _build_ios(ctx: _Ctx, flavor):
    header(f"iOS build ({ctx.mode}) - {_label(flavor)}")
    if not _check_macos():
        return None
    if not _copy_ios_plist(ctx.root, flavor, dry_run=ctx.dry_run):
        return False
    cmd = [ctx.flutter, "build", "ios", f"--{ctx.mode}",
           *_common_args(ctx, flavor, "ios"),
           "--simulator" if ctx.mode == "debug" else "--no-codesign"]
    return run_cmd(cmd, cwd=ctx.root, label="flutter build ios", dry_run=ctx.dry_run)


def _build_ipa(ctx: _Ctx, flavor):
    label = _label(flavor)
    header(f"iOS IPA (release) - {label}")
    if not _check_macos():
        return None
    if not _copy_ios_plist(ctx.root, flavor, dry_run=ctx.dry_run):
        return False
    # same as the manual `flutter build ipa --flavor X -t lib/main.dart` (no --export-method)
    cmd = [ctx.flutter, "build", "ipa", "--release", "-t", _MAIN,
           *_common_args(ctx, flavor, "ipa", _IOS_SYMBOLS, release=True)]
    started = time.time()
    built = run_cmd(cmd, cwd=ctx.root, label=f"flutter build ipa ({label})", dry_run=ctx.dry_run)
    archived = apple.preserve_archive(ctx.root, label, started=started, build_ok=bool(built),
                                      open_it=ctx.open_archive, dry_run=ctx.dry_run)
    return archived and _upload_symbols(ctx, flavor, "ios", _IOS_SYMBOLS, release=True)


def _build_desktop(ctx: _Ctx, flavor, dt: str):
    header(f"{dt} ({ctx.mode}) - {_label(flavor)}")
    if not _check_platform_for_desktop(dt):
        return None
    cmd = [ctx.flutter, "build", dt, f"--{ctx.mode}", "-t", _MAIN,
           *_common_args(ctx, flavor, "desktop", os.path.join("build", dt, "symbols"))]
    return run_cmd(cmd, cwd=ctx.root, label=f"flutter build {dt}", dry_run=ctx.dry_run)


def _steps_for(ctx: _Ctx, flavor):
    return [
        ("web", partial(_build_web, ctx, flavor)),
        ("apk", partial(_build_android, ctx, flavor, "apk")),
        ("aab", partial(_build_android, ctx, flavor, "aab")),
        ("ios", partial(_build_ios, ctx, flavor)),
        ("ipa", partial(_build_ipa, ctx, flavor)),
        *((dt, partial(_build_desktop, ctx, flavor, dt)) for dt in DESKTOP_BUILD_TYPES),
    ]


def _build_flavor(ctx: _Ctx, flavor, build_types, results: list[bool]) -> None:
    for kind, step in _steps_for(ctx, flavor):
        if kind not in build_types:
            continue
        result = step()
        if result is not None:
            results.append(bool(result))


# ---------------------------------------------------------------------------
# Argument handling
# ---------------------------------------------------------------------------

def _resolve_flavors(cfg, args):
    if not cfg.has_flavors:
        return [None]
    if getattr(args, "flavor", None) is None:
        default = cfg.flavor(cfg.default_flavor) or cfg.flavors[0]
        return [default]
    if "all" in args.flavor:
        return list(cfg.flavors)
    return [cfg.flavor(n) for n in args.flavor]


def _resolve_build_types(args):
    seen: set[str] = set()
    build_types: list[str] = []

    def _add(types):
        for t in types:
            if t not in seen:
                seen.add(t)
                build_types.append(t)

    _add(t for t in ALL_PLATFORMS if getattr(args, t, False))
    for shortcut, expanded in _TYPE_SHORTCUTS.items():
        if getattr(args, shortcut.replace("_", "-"), False) or getattr(args, shortcut, False):
            _add(expanded)
    return build_types or list(ALL_BUILD_TYPES)


def _extra_flags(args) -> dict[str, list[str]]:
    ex: dict[str, list[str]] = {k: [] for k in ("web", "apk", "aab", "ios", "ipa", "desktop")}
    if args.analyze_size:
        for k in ("apk", "aab", "ios", "ipa"):
            ex[k].append("--analyze-size")
    if args.split_per_abi:
        ex["apk"].append("--split-per-abi")
    if args.no_tree_shake_icons:
        ex["web"].append("--no-tree-shake-icons")
    return ex


def _build_parser(cfg: ProjectConfig) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ftk build", description="Flutter build - web, Android, iOS, desktop")
    g = parser.add_argument_group("build types")
    for name in ("web", "apk", "aab", "android", "ios", "ipa", "ios-all",
                 "windows", "macos", "linux", "desktop"):
        g.add_argument(f"--{name}", action="store_true")
    if cfg.has_flavors:
        parser.add_argument("--flavor", "-f", nargs="+",
            choices=[*cfg.flavor_names, "all"], metavar="FLAVOR",
            help=f"Flavor(s) (default: {cfg.default_flavor}). Choices: {', '.join(cfg.flavor_names)}, all")
    parser.add_argument("--mode", "-m", choices=["debug", "release"], default=cfg.build.default_mode)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--yes", "-y", action="store_true")
    parser.add_argument("--verbose", "-v", action="store_true")
    parser.add_argument("--no-obfuscate", action="store_true", default=cfg.build.no_obfuscate)
    parser.add_argument("--split-per-abi", action="store_true")
    parser.add_argument("--analyze-size", action="store_true")
    parser.add_argument("--no-tree-shake-icons", action="store_true")
    parser.add_argument("--open-archive", action="store_true",
                        help="iOS: open each flavor's .xcarchive in Xcode Organizer")
    parser.add_argument("--upload-symbols", action="store_true",
                        help="Upload Dart symbols to Crashlytics (needs integrations.crashlytics.apps)")
    return parser


# ---------------------------------------------------------------------------
# Banner / summary / pre-build steps
# ---------------------------------------------------------------------------

def _print_build_banner(project_root, flavors, build_types, mode, dry_run, verbose, no_obfuscate):
    print(f"\n{C.BOLD}{C.CYAN}{'=' * 60}{C.RESET}")
    print(f"{C.BOLD}{C.CYAN}  Flutter Build{C.RESET}")
    print(f"{C.BOLD}{C.CYAN}{'=' * 60}{C.RESET}")
    info(f"Project root : {project_root}")
    info(f"Flavor(s)    : {', '.join(f.name if f else '-' for f in flavors)}")
    info(f"Build types  : {', '.join(build_types)}")
    info(f"Mode         : {mode}")
    extras = [name for name, on in (("DRY RUN", dry_run), ("VERBOSE", verbose),
                                    ("NO OBFUSCATE", no_obfuscate)) if on]
    if extras:
        info(f"Flags        : {', '.join(extras)}")


def _print_flavor_banner(flavor) -> None:
    if not flavor:
        return
    print(f"\n{C.BOLD}{'-' * 60}{C.RESET}")
    print(f"{C.BOLD}  FLAVOR: {flavor.name.upper()}{C.RESET}")
    print(f"{C.BOLD}{'-' * 60}{C.RESET}")


def _print_summary(results: list[bool], *, dry_run: bool) -> int:
    header("Summary")
    failed = results.count(False)
    total = len(results)
    if total == 0:
        warn("No builds were executed.")
    elif dry_run:
        ok(f"Dry run complete - {total} build(s) would run.")
    elif failed == 0:
        ok(f"All {total} build(s) completed successfully.")
    else:
        err(f"{failed}/{total} build(s) failed.")
    print()
    return 0 if (dry_run or failed == 0) else 1


def _prepare_codegen(cfg: ProjectConfig, flutter_exe: str, dry_run: bool) -> bool:
    """Regenerate stale Pigeon output before building. False = abort the build."""
    pre: list[bool] = []
    run_fn = partial(run_cmd, cwd=cfg.root, dry_run=dry_run)
    pigeon.ensure_fresh(cfg, flutter_exe, run_fn, dart_cmd, pre,
                        auto=cfg.codegen.auto_before_build)
    return False not in pre


def run(cfg: ProjectConfig, argv: list[str]) -> int:
    args = _build_parser(cfg).parse_args(argv)
    flavors = _resolve_flavors(cfg, args)
    build_types = _resolve_build_types(args)

    _print_build_banner(cfg.root, flavors, build_types, args.mode,
                        args.dry_run, args.verbose, args.no_obfuscate)

    flutter_exe = find_flutter()
    if not flutter_exe:
        err("Flutter not found - cannot build.")
        return 1
    ok(f"Flutter found: {flutter_exe}")
    clear_flutter_lock(flutter_exe)

    if not _prepare_codegen(cfg, flutter_exe, args.dry_run):
        return 1

    ctx = _Ctx(flutter=flutter_exe, cfg=cfg, mode=args.mode, dry_run=args.dry_run,
               verbose=args.verbose, no_obfuscate=args.no_obfuscate,
               open_archive=args.open_archive,
               upload_symbols=args.upload_symbols, extra=_extra_flags(args))

    results: list[bool] = []
    for flavor in flavors:
        _print_flavor_banner(flavor)
        _build_flavor(ctx, flavor, build_types, results)
    return _print_summary(results, dry_run=args.dry_run)