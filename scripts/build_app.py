"""Build an unsigned local macOS application wrapper around the menu-bar client."""

from __future__ import annotations

import os
import plistlib
import shlex
import shutil
from pathlib import Path


def build() -> Path:
    root = Path(__file__).resolve().parents[1]
    executable = root / ".venv" / "bin" / "gesture-command"
    if not executable.exists():
        raise SystemExit("run ./install.sh before building the app wrapper")
    bundle = root / "dist" / "SkeletonEngine.app"
    contents = bundle / "Contents"
    macos = contents / "MacOS"
    if bundle.exists():
        shutil.rmtree(bundle)
    macos.mkdir(parents=True)
    launcher = macos / "SkeletonEngine"
    launcher.write_text(
        "#!/bin/zsh\nexec " + shlex.quote(str(executable)) + " menubar\n",
        encoding="utf-8",
    )
    os.chmod(launcher, 0o755)  # noqa: S103 -- app launchers must be executable
    info = {
        "CFBundleDevelopmentRegion": "fr",
        "CFBundleDisplayName": "Skeleton Engine",
        "CFBundleExecutable": "SkeletonEngine",
        "CFBundleIdentifier": "com.skeletonengine.menubar",
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleName": "Skeleton Engine",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": "1.0.0",
        "LSMinimumSystemVersion": "13.0",
        "LSUIElement": True,
        "NSCameraUsageDescription": "Skeleton Engine uses the camera for local hand tracking.",
    }
    with (contents / "Info.plist").open("wb") as plist:
        plistlib.dump(info, plist)
    print(bundle)
    return bundle


if __name__ == "__main__":
    build()
