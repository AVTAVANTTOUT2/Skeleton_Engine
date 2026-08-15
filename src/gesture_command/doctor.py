"""Read-only installation diagnostics."""

from __future__ import annotations

import importlib
import platform
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from gesture_command.camera.devices import camera_authorization_status, list_cameras
from gesture_command.daemon.runner import DaemonController
from gesture_command.database import DEFAULT_DB_PATH, Database
from gesture_command.macos import MacOSController, ScreenTopology
from gesture_command.macos.service import service_status
from gesture_command.tracking import ModelManager
from gesture_command.tracking.mediapipe_tracker import DEFAULT_MODEL_PATH


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    status: str
    details: str


def run_doctor(database_path: str | Path = DEFAULT_DB_PATH) -> dict[str, Any]:
    checks: list[Check] = []
    version = sys.version_info
    checks.append(
        Check(
            "python",
            "pass" if (3, 11) <= version[:2] <= (3, 12) else "fail",
            f"{platform.python_version()} ({sys.executable}); MediaPipe target is 3.11-3.12",
        )
    )
    checks.append(
        Check(
            "macOS",
            "pass" if platform.system() == "Darwin" else "fail",
            f"{platform.platform()} / {platform.machine()}",
        )
    )
    for package in ("mediapipe", "cv2", "pynput", "AVFoundation", "Quartz", "fastapi"):
        try:
            module = importlib.import_module(package)
            package_version = getattr(module, "__version__", "available")
            checks.append(Check(package, "pass", str(package_version)))
        except Exception as exc:
            checks.append(Check(package, "fail", str(exc)))
    cameras = list_cameras()
    checks.append(
        Check(
            "camera_permission",
            "pass" if camera_authorization_status() == "authorized" else "warn",
            camera_authorization_status(),
        )
    )
    checks.append(
        Check(
            "camera",
            "pass" if cameras else "fail",
            ", ".join(item.name for item in cameras) or "none",
        )
    )
    controller = MacOSController()
    checks.append(
        Check(
            "accessibility",
            "pass" if controller.accessibility_trusted(False) else "fail",
            "trusted"
            if controller.accessibility_trusted(False)
            else "grant Accessibility permission",
        )
    )
    input_monitoring = controller.input_monitoring_trusted(False)
    checks.append(
        Check(
            "input_monitoring",
            "pass" if input_monitoring else "fail",
            "trusted" if input_monitoring else "grant Input Monitoring permission",
        )
    )
    displays = ScreenTopology().displays
    checks.append(
        Check(
            "displays",
            "pass" if displays else "fail",
            "; ".join(
                f"{item.name} {item.width:.0f}x{item.height:.0f}pt scale={item.scale:.2f}"
                for item in displays
            ),
        )
    )
    model_valid = DEFAULT_MODEL_PATH.exists() and ModelManager().valid(DEFAULT_MODEL_PATH)
    checks.append(
        Check(
            "model",
            "pass" if model_valid else ("fail" if DEFAULT_MODEL_PATH.exists() else "warn"),
            str(DEFAULT_MODEL_PATH)
            if model_valid
            else (
                "checksum/size validation failed; run model-install"
                if DEFAULT_MODEL_PATH.exists()
                else "downloaded on first engine start"
            ),
        )
    )
    database = Database(database_path)
    try:
        database.initialize()
        integrity = database.integrity_check()
        checks.append(Check("database", "pass" if integrity == "ok" else "fail", integrity))
    except Exception as exc:
        checks.append(Check("database", "fail", str(exc)))
    finally:
        database.close()
    daemon = DaemonController(database_path).status()
    checks.append(
        Check(
            "api",
            "fail" if daemon["port_conflict"] else ("pass" if daemon["api"] else "warn"),
            "port occupied by another service"
            if daemon["port_conflict"]
            else ("reachable" if daemon["api"] else "offline"),
        )
    )
    service = service_status()
    checks.append(
        Check(
            "service",
            "pass" if service["loaded"] else "warn",
            "loaded" if service["loaded"] else "not loaded",
        )
    )
    return {
        "ok": all(check.status != "fail" for check in checks),
        "checks": [asdict(check) for check in checks],
    }
