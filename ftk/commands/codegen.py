"""Flutter code generation - Pigeon, build_runner (+ flutter_gen_runner auto) and custom generators."""
from __future__ import annotations
import argparse
from functools import partial

from ftk import pigeon
from ftk.common import (
    C, find_flutter, header, ok, warn, err, info,
    run_cmd, clear_flutter_lock, dart_cmd, has_package,
)
from ftk.config import ProjectConfig

_RUNNER_STEPS = ("clean", "build", "watch")


def _select_steps(args, cfg: ProjectConfig, *, has_runner: bool, has_pigeon: bool) -> list[tuple[str, str]]:
    """(step, name) pairs in execution order; name is only used by custom steps.

    Explicit flags win. With no flag, everything that is available runs:
    pigeon, build_runner build, then every codegen.custom entry.
    """
    chosen = [(s, "") for s in ("pigeon", "clean", "build") if getattr(args, s)]
    chosen += [("custom", name) for name in args.custom or []]
    if args.watch:                       # last: it never returns on its own
        chosen.append(("watch", ""))
    if chosen:
        return chosen
    steps = [("pigeon", "")] if has_pigeon else []
    steps += [("build", "")] if has_runner else []
    return steps + [("custom", name) for name in cfg.codegen.custom]


def _resolve_argv(argv: list[str], flutter_exe: str) -> list[str]:
    """`flutter` / `dart` in a custom command resolve to the SDK that ftk found."""
    head = {"flutter": [flutter_exe], "dart": dart_cmd(flutter_exe)}.get(argv[0])
    return [*head, *argv[1:]] if head else list(argv)


def _run_custom(cfg: ProjectConfig, name: str, flutter_exe: str, run_fn, results: list[bool]) -> None:
    header(f"custom generator: {name}")
    argv = cfg.codegen.custom.get(name)
    if not argv:
        err(f"No generator '{name}' in ftk.yaml (codegen.custom).")
        results.append(False)
        return
    results.append(run_fn(_resolve_argv(argv, flutter_exe), label=" ".join(argv)))


def _run_runner_step(step: str, flutter_exe: str, run_fn, results: list[bool]) -> None:
    header(f"build_runner {step}")
    if step == "watch":
        info("Watching for changes. Use the Stop button to exit.")
    if step != "clean":
        info("flutter_gen_runner runs automatically if present in pubspec.")
    results.append(run_fn(dart_cmd(flutter_exe, "run", "build_runner", step),
                          label=f"dart run build_runner {step}"))


def _print_banner(project_root: str, dry_run: bool) -> None:
    print(f"\n{C.BOLD}{C.CYAN}{'=' * 60}{C.RESET}")
    print(f"{C.BOLD}{C.CYAN}  Flutter Code Generation{C.RESET}")
    print(f"{C.BOLD}{C.CYAN}{'=' * 60}{C.RESET}")
    info(f"Project root : {project_root}")
    if dry_run:
        info("Mode         : DRY RUN")


def _print_summary(results: list[bool], *, dry_run: bool) -> int:
    header("Summary")
    failed = results.count(False)
    total = len(results)
    if total == 0:
        warn("No steps were executed.")
    elif dry_run:
        ok(f"Dry run complete - {total} step(s) would run.")
    elif failed == 0:
        ok(f"All {total} step(s) completed successfully.")
    else:
        err(f"{failed}/{total} step(s) failed.")
    print()
    return 0 if (dry_run or failed == 0) else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ftk codegen",
        description="Code generation: Pigeon, build_runner and custom generators",
    )
    parser.add_argument("--pigeon", action="store_true",
                        help="dart run pigeon for every input (pigeons/*.dart or codegen.pigeon)")
    parser.add_argument("--build", action="store_true", help="build_runner build (one-shot)")
    parser.add_argument("--watch", action="store_true",
                        help="build_runner watch (continuous, use Stop to exit)")
    parser.add_argument("--clean", action="store_true", help="build_runner clean (clear cache)")
    parser.add_argument("--custom", nargs="+", metavar="NAME",
                        help="run these generators from codegen.custom in ftk.yaml")
    parser.add_argument("--dry-run", action="store_true")
    return parser


def run(cfg: ProjectConfig, argv: list[str]) -> int:
    args = _build_parser().parse_args(argv)
    _print_banner(cfg.root, args.dry_run)

    flutter_exe = find_flutter()
    if not flutter_exe:
        err("Flutter not found.")
        return 1
    ok(f"Flutter found: {flutter_exe}")
    clear_flutter_lock(flutter_exe)

    has_runner = has_package(cfg.root, "build_runner")
    has_pigeon = bool(pigeon.inputs(cfg))
    steps = _select_steps(args, cfg, has_runner=has_runner, has_pigeon=has_pigeon)
    if not steps:
        warn("Nothing to generate: no pigeon input, no build_runner in pubspec.yaml "
             "and no codegen.custom in ftk.yaml.")
        return 1
    if not has_runner and any(step in _RUNNER_STEPS for step, _ in steps):
        warn("build_runner not found in pubspec.yaml (add it to dev_dependencies).")
        return 1

    run_fn = partial(run_cmd, cwd=cfg.root, dry_run=args.dry_run, no_stdin=True)
    results: list[bool] = []
    for step, name in steps:
        if step == "pigeon":
            pigeon.run(cfg, flutter_exe, run_fn, dart_cmd, results)
        elif step == "custom":
            _run_custom(cfg, name, flutter_exe, run_fn, results)
        else:
            _run_runner_step(step, flutter_exe, run_fn, results)
    return _print_summary(results, dry_run=args.dry_run)