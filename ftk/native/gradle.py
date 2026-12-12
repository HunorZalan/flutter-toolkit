"""Gradle diagnostics for an Android project."""
from __future__ import annotations
import glob
import json
import os
import re
import urllib.request

from ftk.common import ok, warn, info, header

_AGP_RES = (
    re.compile(r"""com\.android\.(?:application|library)["']?\)?\s*version\s*["']([\d.]+)"""),
    re.compile(r"""com\.android\.tools\.build:gradle:([\d.]+)"""),
)
_KOTLIN_RE = re.compile(r"""org\.jetbrains\.kotlin\.android["']?\)?\s*version\s*["']([\d.]+)""")
_JVMARGS = "org.gradle.jvmargs"
_CONFIG_CACHE = "org.gradle.configuration-cache"
_FLAG_HINTS = (
    ("org.gradle.parallel", "parallel project execution"),
    ("org.gradle.caching", "build cache"),
    (_CONFIG_CACHE, "configuration cache (test with .problems=warn first)"),
)


def _props(path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    out[k.strip()] = v.strip()
    except OSError:
        pass
    return out


def _find(patterns, files) -> str | None:
    for fp in files:
        try:
            with open(fp, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            continue
        for rx in patterns:
            m = rx.search(text)
            if m:
                return m.group(1)
    return None


def _latest_gradle() -> str | None:
    try:
        with urllib.request.urlopen("https://services.gradle.org/versions/current", timeout=3) as r:
            return str(json.load(r).get("version"))
    except Exception:
        return None


def _heap_mb(jvmargs: str) -> int | None:
    m = re.search(r"-Xmx(\d+)([gGmM])", jvmargs)
    if not m:
        return None
    return int(m.group(1)) * (1024 if m.group(2) in "gG" else 1)


def _report_wrapper(android: str, check_latest: bool) -> None:
    wrapper = _props(os.path.join(android, "gradle", "wrapper", "gradle-wrapper.properties"))
    m = re.search(r"gradle-([\d.]+)", wrapper.get("distributionUrl", ""))
    current = m.group(1) if m else None
    latest = _latest_gradle() if check_latest else None
    info(f"Gradle wrapper : {current or '?'}" + (f"   (latest: {latest})" if latest else ""))
    if current and latest and current != latest:
        warn("A newer Gradle exists - check release notes/advisories, but your AGP version limits the choice.")


def _report_plugins(android: str) -> None:
    files = [os.path.join(android, n) for n in
             ("settings.gradle.kts", "settings.gradle", "build.gradle.kts", "build.gradle")]
    files += glob.glob(os.path.join(android, "app", "build.gradle*"))
    info(f"AGP            : {_find(_AGP_RES, files) or '?'}")
    info(f"Kotlin plugin  : {_find((_KOTLIN_RE,), files) or '?'}")


def _report_heap(props: dict[str, str]) -> None:
    jvmargs = props.get(_JVMARGS, "")
    mb = _heap_mb(jvmargs)
    if mb is None:
        warn(f"{_JVMARGS} has no -Xmx (Gradle default heap is small).")
    elif mb >= 2048:
        ok(f"{_JVMARGS} : {jvmargs}")
    else:
        warn(f"{_JVMARGS} : {jvmargs}  (low - consider 2g+)")


def _report_flags(props: dict[str, str]) -> None:
    for key, hint in _FLAG_HINTS:
        val = props.get(key)
        (ok if val == "true" else info)(f"{key:<34}: {val or 'not set'}   [{hint}]")
    if props.get(_CONFIG_CACHE) == "true" and props.get(f"{_CONFIG_CACHE}.problems") != "warn":
        info(f"Tip: {_CONFIG_CACHE}.problems=warn turns plugin incompatibilities into warnings while migrating.")


def report(project_root: str, *, check_latest: bool = True) -> None:
    header("Gradle / Android build settings")
    android = os.path.join(project_root, "android")
    if not os.path.isdir(android):
        warn("android/ not found.")
        return
    _report_wrapper(android, check_latest)
    _report_plugins(android)
    props = _props(os.path.join(android, "gradle.properties"))
    _report_heap(props)
    _report_flags(props)