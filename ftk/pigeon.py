"""Pigeon support: find inputs, detect stale outputs, run the generator."""
from __future__ import annotations
import glob
import os
import re

from ftk.common import header, warn, info
from ftk.config import ProjectConfig

_OUT_RE = re.compile(r"""\b(\w+Out)\s*:\s*['"]([^'"]+)['"]""")   # dartOut: 'lib/x.g.dart'


def inputs(cfg: ProjectConfig) -> list[str]:
    patterns = cfg.codegen.pigeon or ["pigeons/*.dart"]
    found: list[str] = []
    for p in patterns:
        found += glob.glob(os.path.join(cfg.root, p))
    return sorted({f for f in found if os.path.isfile(f)})


def outputs(input_file: str, root: str) -> list[str]:
    try:
        with open(input_file, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return []
    return [os.path.join(root, m.group(2)) for m in _OUT_RE.finditer(text)]


def stale(cfg: ProjectConfig) -> list[tuple[str, str]]:
    """[(input, reason)] for inputs whose generated files are missing or older."""
    out: list[tuple[str, str]] = []
    for inp in inputs(cfg):
        outs = outputs(inp, cfg.root)
        if not outs:
            continue
        missing = [o for o in outs if not os.path.isfile(o)]
        if missing:
            out.append((inp, f"missing {os.path.relpath(missing[0], cfg.root)}"))
            continue
        older = [o for o in outs if os.path.getmtime(o) < os.path.getmtime(inp)]
        if older:
            out.append((inp, f"{os.path.relpath(older[0], cfg.root)} is older than its input"))
    return out


def run(cfg, flutter_exe, run_fn, dart_cmd, results) -> None:
    header("Pigeon")
    ins = inputs(cfg)
    if not ins:
        warn("No pigeon input found (pigeons/*.dart, or codegen.pigeon in ftk.yaml).")
        return
    for inp in ins:
        rel = os.path.relpath(inp, cfg.root)
        results.append(run_fn(dart_cmd(flutter_exe, "run", "pigeon", "--input", rel), label=f"pigeon {rel}"))


def ensure_fresh(cfg, flutter_exe, run_fn, dart_cmd, results, *, auto: bool) -> None:
    pending = stale(cfg)
    for inp, why in pending:
        warn(f"Pigeon output stale: {os.path.relpath(inp, cfg.root)} ({why})")
    if not pending:
        return
    if auto:
        run(cfg, flutter_exe, run_fn, dart_cmd, results)
    else:
        info("Run Code Generation -> pigeon, or set codegen.auto_before_build: true in ftk.yaml.")
        