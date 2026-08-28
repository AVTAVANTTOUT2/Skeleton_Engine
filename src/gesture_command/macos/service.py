"""Per-user LaunchAgent installation without root."""

from __future__ import annotations

import os
import plistlib
import subprocess  # nosec B404
import sys
import tempfile
from pathlib import Path
from typing import Any

from gesture_command.daemon.runner import daemon_command
from gesture_command.database import APP_DIR, DEFAULT_DB_PATH

LABEL = "com.skeletonengine.agent"
LAUNCH_AGENTS = Path.home() / "Library" / "LaunchAgents"
PLIST_PATH = LAUNCH_AGENTS / f"{LABEL}.plist"


def launch_agent_payload(database_path: str | Path = DEFAULT_DB_PATH) -> dict[str, Any]:
    return {
        "Label": LABEL,
        "ProgramArguments": daemon_command(Path(database_path).expanduser(), sys.executable),
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ProcessType": "Interactive",
        "LowPriorityIO": True,
        "StandardOutPath": str(APP_DIR / "launchagent.log"),
        "StandardErrorPath": str(APP_DIR / "launchagent.error.log"),
        "EnvironmentVariables": {
            # No OPENCV_AVFOUNDATION_SKIP_AUTH: see DaemonController.start — forcing
            # it on prevents OpenCV from ever resolving an undetermined TCC status.
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        },
    }


def install_service(database_path: str | Path = DEFAULT_DB_PATH) -> Path:
    LAUNCH_AGENTS.mkdir(parents=True, exist_ok=True)
    APP_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    payload = launch_agent_payload(database_path)
    with tempfile.NamedTemporaryFile(dir=LAUNCH_AGENTS, delete=False) as temporary:
        plistlib.dump(payload, temporary, fmt=plistlib.FMT_XML, sort_keys=True)
        temporary_path = Path(temporary.name)
    os.chmod(temporary_path, 0o600)
    os.replace(temporary_path, PLIST_PATH)
    domain = f"gui/{os.getuid()}"
    subprocess.run(  # nosec B603
        ["/bin/launchctl", "bootout", domain, str(PLIST_PATH)],
        capture_output=True,
        check=False,
    )
    result = subprocess.run(  # nosec B603
        ["/bin/launchctl", "bootstrap", domain, str(PLIST_PATH)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "launchctl bootstrap failed")
    return PLIST_PATH


def uninstall_service() -> bool:
    if not PLIST_PATH.exists():
        return False
    domain = f"gui/{os.getuid()}"
    subprocess.run(  # nosec B603
        ["/bin/launchctl", "bootout", domain, str(PLIST_PATH)],
        capture_output=True,
        check=False,
    )
    PLIST_PATH.unlink()
    return True


def service_status() -> dict[str, Any]:
    domain = f"gui/{os.getuid()}/{LABEL}"
    result = subprocess.run(  # nosec B603
        ["/bin/launchctl", "print", domain], capture_output=True, text=True, check=False
    )
    return {
        "installed": PLIST_PATH.exists(),
        "loaded": result.returncode == 0,
        "details": result.stdout[-4000:] if result.returncode == 0 else result.stderr.strip(),
        "plist": str(PLIST_PATH),
    }


def restart_service() -> None:
    domain = f"gui/{os.getuid()}/{LABEL}"
    result = subprocess.run(  # nosec B603
        ["/bin/launchctl", "kickstart", "-k", domain],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "launchctl kickstart failed")
