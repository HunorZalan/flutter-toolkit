"""Apple helpers shared by every framework (Flutter, React Native, KMP, ...)."""
from __future__ import annotations
import os
import shutil
import subprocess
import time

from ftk.common import ok, warn, err, info


def preserve_archive(project_root: str, label: str, *, started: float, build_ok: bool,
                     open_it: bool, dry_run: bool) -> bool:
    """Copy build/ios/archive/Runner.xcarchive to build/ios/archives/<label>.xcarchive and
    optionally open the COPY in Xcode, so the next flavor cannot overwrite it mid-import."""
    src = os.path.join(project_root, "build", "ios", "archive", "Runner.xcarchive")
    dst = os.path.join(project_root, "build", "ios", "archives", f"{label}.xcarchive")
    if dry_run:
        info(f"[dry-run] would copy archive -> build/ios/archives/{label}.xcarchive"
             + (" and open it" if open_it else ""))
        return True
    if not os.path.isdir(src) or os.path.getmtime(src) < started:
        if build_ok:
            err("Archive not found after a successful build.")
        return False
    if not build_ok:
        warn("IPA export failed, but the archive was created - continuing with the archive.")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.rmtree(dst, ignore_errors=True)
    try:
        subprocess.run(["ditto", src, dst], check=True)   # keeps symlinks/signatures intact
    except (OSError, subprocess.CalledProcessError) as exc:
        err(f"Could not copy the archive: {exc}")
        return False
    ok(f"Archive saved: build/ios/archives/{label}.xcarchive")
    if open_it:
        subprocess.run(["open", dst], check=False)
        ok("Opened in Xcode Organizer.")
        time.sleep(2)   # let Xcode pick it up before the next build starts
    return True
