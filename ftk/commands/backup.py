"""Create archive backup of the project."""
from __future__ import annotations
import argparse
import os
import re
import sys
import tarfile
import getpass
import zipfile
import time
from datetime import datetime
from pathlib import Path

from ftk.common import header, ok, warn, err, info, confirm, fmt_size, missing_dep
from ftk.config import ProjectConfig


FORMATS: dict[str, dict] = {
    "zip":     {"ext": ".zip",     "label": "ZIP (.zip)  -  universal, no encryption"},
    "zip-aes": {"ext": ".zip",     "label": "ZIP AES-256 (.zip)  -  password protected"},
    "tar.gz":  {"ext": ".tar.gz",  "label": "TAR+GZip (.tar.gz)  -  fast"},
    "tar.bz2": {"ext": ".tar.bz2", "label": "TAR+BZip2 (.tar.bz2)  -  balanced"},
    "tar.xz":  {"ext": ".tar.xz",  "label": "TAR+XZ (.tar.xz)  -  best ratio"},
    "tar":     {"ext": ".tar",     "label": "TAR (.tar)  -  no compression"},
    "7z":      {"ext": ".7z",      "label": "7-Zip (.7z)  -  encrypted headers"},
    "tar.zst": {"ext": ".tar.zst", "label": "TAR+Zstd (.tar.zst)  -  modern/fast"},
}
TAR_MODES = {"tar.gz": "w:gz", "tar.bz2": "w:bz2", "tar.xz": "w:xz", "tar": "w:"}


class _Progress:
    def __init__(self, total: int):
        self.total = total
        self.last = 0.0
        self.width = 30

    def update(self, current: int, raw_bytes: int, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self.last < 0.1:
            return
        self.last = now
        filled = int(self.width * current / self.total) if self.total else 0
        bar = "#" * filled + "." * (self.width - filled)
        print(
            f"  [{bar}] {current:>{len(str(self.total))}}/{self.total}  {fmt_size(raw_bytes)}",
            flush=True,
        )


def _timestamp() -> str:
    return datetime.now().strftime("%Y-%m-%d_%H-%M")


def _slugify(name: str) -> str:
    """Turn a project id/name into a safe filename prefix."""
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", name.strip())
    slug = re.sub(r"_+", "_", slug).strip("_")
    return slug or "project"


def _project_prefix(cfg: ProjectConfig) -> str:
    return _slugify(cfg.id or cfg.name or Path(cfg.root).name)


def _backup_regex(prefix: str) -> re.Pattern:
    return re.compile(rf"^{re.escape(prefix)}_backup_\d{{4}}-\d{{2}}-\d{{2}}_\d{{2}}-\d{{2}}\.")


def _backup_glob(prefix: str) -> str:
    return f"{prefix}_backup_*"


def _default_output_dir(project_root: str) -> Path:
    root = Path(project_root)
    return root.parent / f"{root.name}_backups"


def _build_output_path(project_root: str, fmt: str, output: str | None, prefix: str) -> Path:
    ext = FORMATS[fmt]["ext"]
    name = f"{prefix}_backup_{_timestamp()}{ext}"
    if output:
        p = Path(output).expanduser()
        return p / name if p.is_dir() or not p.suffix else p
    return _default_output_dir(project_root) / name


def _should_skip_file(
    file_path: Path,
    root: Path,
    excludes: set[str],
    backup_re: re.Pattern,
    out_resolved: Path | None,
) -> bool:
    """Specifies whether a particular file should be excluded from the archive."""
    if out_resolved and file_path == out_resolved:
        return True

    if file_path.parent == root and file_path.name in excludes:
        return True

    rel_parts = file_path.relative_to(root).parts
    if len(rel_parts) == 1 and backup_re.match(rel_parts[0]):
        return True

    return False


def _collect_files(project_root: str, excludes: set[str], out_path: Path, backup_re: re.Pattern) -> list[Path]:
    root = Path(project_root)
    try:
        out_resolved = out_path.resolve()
        out_dir_resolved = out_path.parent.resolve()
    except OSError:
        out_resolved = out_dir_resolved = None

    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dp = Path(dirpath)
        if out_dir_resolved and dp.resolve() == out_dir_resolved:
            dirnames.clear()
            continue
        dirnames[:] = [d for d in dirnames if d not in excludes]
        for fn in filenames:
            p = dp / fn
            if not _should_skip_file(p, root, excludes, backup_re, out_resolved):
                files.append(p)
    return files

def _rotate_backups(out_dir: Path, keep: int, backup_glob: str) -> int:
    if keep <= 0:
        return 0
    candidates = sorted(
        (p for p in out_dir.glob(backup_glob) if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    deleted = 0
    for p in candidates[keep:]:
        try:
            p.unlink()
            deleted += 1
            info(f"Rotated out  : {p.name}")
        except OSError as e:
            warn(f"Could not delete {p.name}: {e}")
    return deleted

def _arcname(f: Path, root: Path) -> str:
    return str(Path(root.name) / f.relative_to(root))

def _create_zip(out: Path, files: list[Path], root: Path, password: str | None) -> int:
    """Plain ZIP if password is falsy, AES-256 encrypted ZIP otherwise."""
    if password:
        try:
            import pyzipper
        except ImportError:
            missing_dep("pyzipper", "backup")
            return -1
        zf_cm = pyzipper.AESZipFile(out, "w",
                                    compression=pyzipper.ZIP_DEFLATED,
                                    encryption=pyzipper.WZ_AES)
    else:
        zf_cm = zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED)

    total_raw = 0
    n = len(files)
    prog = _Progress(n)
    with zf_cm as zf:
        if password:
            zf.setpassword(password.encode())
        for i, f in enumerate(files, 1):
            zf.write(f, _arcname(f, root))
            total_raw += f.stat().st_size
            prog.update(i, total_raw, force=(i == n))
    print()
    return total_raw


def _create_tar(out: Path, files: list[Path], root: Path, mode: str) -> int:
    total_raw = 0
    n = len(files)
    prog = _Progress(n)
    with tarfile.open(out, mode) as tf:  # NOSONAR - write-only archive creation
        for i, f in enumerate(files, 1):
            tf.add(f, arcname=_arcname(f, root))
            total_raw += f.stat().st_size
            prog.update(i, total_raw, force=(i == n))
    print()
    return total_raw


def _create_7z(out: Path, files: list[Path], root: Path, password: str) -> int:
    try:
        import py7zr
    except ImportError:
        missing_dep("py7zr", "backup")
        return -1
    total_raw = 0
    n = len(files)
    prog = _Progress(n)
    with py7zr.SevenZipFile(out, "w",
                            password=password or None,
                            header_encryption=bool(password),
                            filters=[{"id": py7zr.FILTER_LZMA2, "preset": 1}]) as zf:
        for i, f in enumerate(files, 1):
            zf.write(f, _arcname(f, root))
            total_raw += f.stat().st_size
            prog.update(i, total_raw, force=(i == n))
    print()
    return total_raw


def _create_tar_zst(out: Path, files: list[Path], root: Path) -> int:
    try:
        import zstandard
    except ImportError:
        missing_dep("zstandard", "backup")
        return -1
    total_raw = 0
    n = len(files)
    prog = _Progress(n)
    cctx = zstandard.ZstdCompressor(level=3)
    with out.open("wb") as raw_f:
        with cctx.stream_writer(raw_f) as zst_f:
            with tarfile.open(fileobj=zst_f, mode="w|") as tf:  # NOSONAR - write-only archive creation
                for i, f in enumerate(files, 1):
                    tf.add(f, arcname=_arcname(f, root))
                    total_raw += f.stat().st_size
                    prog.update(i, total_raw, force=(i == n))
    print()
    return total_raw


def _encryption_label(fmt, password):
    if fmt == "zip-aes":
        return "Yes (AES-256)" if password else "Password required"
    if fmt == "7z" and password:
        return "Encrypted (7z)"
    return "No"


def _dispatch_archive(fmt, tmp_out, files, root, password):
    if fmt == "zip":
        return _create_zip(tmp_out, files, root, None)
    if fmt == "zip-aes":
        return _create_zip(tmp_out, files, root, password)
    if fmt == "7z":
        return _create_7z(tmp_out, files, root, password)
    if fmt == "tar.zst":
        return _create_tar_zst(tmp_out, files, root)
    return _create_tar(tmp_out, files, root, TAR_MODES[fmt])


def _print_summary(fmt, exclude_set, out, keep, password, project_root):
    header("Flutter Project Backup")
    info(f"Project root : {project_root}")
    info(f"Format       : {FORMATS[fmt]['label']}")
    info(f"Encrypted    : {_encryption_label(fmt, password)}")
    info(f"Output       : {out}")
    if exclude_set:
        info(f"Excluding    : {', '.join(sorted(exclude_set))}")
    else:
        info("Excluding    : (nothing - full archive)")
    if keep > 0:
        info(f"Keep         : {keep} most recent backup(s)")


def _run_dry_run(project_root, exclude_set, out, backup_re):
    info("[dry-run] Scanning files for preview...")
    files = _collect_files(project_root, exclude_set, out, backup_re)
    raw_total = sum(f.stat().st_size for f in files)
    info(f"Would archive: {len(files):,} files  ({fmt_size(raw_total)})")
    info("[dry-run] No archive will be created.")


def _create_and_report(fmt, out, files, root, password, keep, backup_glob):
    tmp_out = out.with_suffix(out.suffix + ".tmp")
    try:
        raw = _dispatch_archive(fmt, tmp_out, files, root, password)
        if raw < 0:
            return 1
        tmp_out.replace(out)
        compressed = out.stat().st_size
        ratio = (1 - compressed / raw) * 100 if raw else 0.0
        ok(f"Archive      : {out.name}")
        ok(f"Raw size     : {fmt_size(raw)}")
        ok(f"Compressed   : {fmt_size(compressed)}  ({ratio:.1f}% saved)")
        ok(f"Location     : {out}")
        if keep > 0:
            deleted = _rotate_backups(out.parent, keep, backup_glob)
            if deleted:
                ok(f"Rotated      : removed {deleted} old backup(s)")
        return 0
    except Exception as exc:
        err(f"Archive failed: {exc}")
        for stray in (tmp_out, out):
            try: stray.unlink(missing_ok=True)
            except OSError: pass
        return 1


def _list_project_folders(project_root, default_excludes):
    """Print project directories with exclusion markers."""
    for p in sorted(Path(project_root).iterdir()):
        if p.is_dir():
            marker = " [default-excluded]" if p.name in default_excludes else ""
            print(f"{p.name}{marker}")


def _build_parser(default_fmt: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ftk backup", description="Create a timestamped project archive")
    parser.add_argument("--format", "-f", choices=list(FORMATS), default=default_fmt)
    parser.add_argument("--exclude", "-e", nargs="+", default=[])
    parser.add_argument("--no-default-excludes", action="store_true")
    parser.add_argument("--output", "-o")
    parser.add_argument("--keep", "-k", type=int, default=0)
    parser.add_argument("--yes", "-y", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--list-folders", action="store_true")
    return parser


def _resolve_password(fmt: str, bcfg, *, dry_run: bool) -> str | None:
    """Archive password; None = abort."""
    password = bcfg.resolved_password()
    if not (fmt == "zip-aes" and not password and not dry_run):
        return password
    if not sys.stdin.isatty():
        err("zip-aes requires a password (integrations.backup.password_env or password in ftk.yaml)")
        return None
    password = getpass.getpass("  Archive password: ")
    if password and password == getpass.getpass("  Repeat password : "):
        return password
    err("Password empty or doesn't match.")
    return None


def _exclude_set(args, default_excludes: set[str]) -> set[str]:
    excludes = set(args.exclude)
    if not args.no_default_excludes:
        excludes |= default_excludes
    return excludes


def _archive_project(args, cfg, out, exclude_set, password, backup_re, backup_glob) -> int:
    info("Scanning files...")
    files = _collect_files(cfg.root, exclude_set, out, backup_re)
    if not files:
        err("No files found to archive.")
        return 1
    raw_total = sum(f.stat().st_size for f in files)
    info(f"Files found  : {len(files):,}  ({fmt_size(raw_total)})")
    if not confirm(f"Create {FORMATS[args.format]['label']} backup of {fmt_size(raw_total)}?",
                   auto_yes=args.yes):
        warn("Backup cancelled.")
        return 1
    info("Creating archive...")
    out.parent.mkdir(parents=True, exist_ok=True)
    return _create_and_report(args.format, out, files, Path(cfg.root), password, args.keep, backup_glob)


def run(cfg: ProjectConfig, argv: list[str]) -> int:
    bcfg = cfg.integrations.backup
    if bcfg is None:
        err("integrations.backup is not configured in ftk.yaml")
        return 1
    prefix = _project_prefix(cfg)
    default_fmt = bcfg.default_format if bcfg.default_format in FORMATS else "zip"
    default_excludes = set(bcfg.default_excludes)
    args = _build_parser(default_fmt).parse_args(argv)

    if args.list_folders:
        _list_project_folders(cfg.root, default_excludes)
        return 0
    password = _resolve_password(args.format, bcfg, dry_run=args.dry_run)
    if password is None:
        return 1

    out = _build_output_path(cfg.root, args.format, args.output or bcfg.output_dir or None, prefix)
    exclude_set = _exclude_set(args, default_excludes)
    _print_summary(args.format, exclude_set, out, args.keep, password, cfg.root)
    backup_re = _backup_regex(prefix)
    if args.dry_run:
        _run_dry_run(cfg.root, exclude_set, out, backup_re)
        return 0
    return _archive_project(args, cfg, out, exclude_set, password, backup_re, _backup_glob(prefix))

