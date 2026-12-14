"""Upload Dart symbols (--split-debug-info) to Firebase Crashlytics (experimental)."""
from __future__ import annotations
import glob
import os
import shutil

from ftk.common import warn, err, info, run_cmd


def upload(cfg, label, platform, symbols_dir, *, dry_run) -> bool:
    app_id = cfg.integrations.crashlytics.apps.get(label, {}).get(platform, "")
    if not app_id:
        info(f"Crashlytics: no {platform} app id for '{label}' in ftk.yaml - symbols not uploaded.")
        return True
    files = sorted(glob.glob(os.path.join(symbols_dir, "*.symbols")))
    if not files and not dry_run:
        warn(f"Crashlytics: no *.symbols in {symbols_dir} (was the build obfuscated?)")
        return True
    firebase = shutil.which("firebase")
    if not firebase:
        err("Firebase CLI not found (npm install -g firebase-tools).")
        return False
    return run_cmd([firebase, "crashlytics:symbols:upload", f"--app={app_id}", *files],
                   cwd=cfg.root, label=f"crashlytics symbols ({label}/{platform})", dry_run=dry_run)