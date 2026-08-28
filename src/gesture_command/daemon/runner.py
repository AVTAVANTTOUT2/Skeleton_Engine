"""Foreground daemon used directly and by launchd."""

from __future__ import annotations

import fcntl
import json
import os
import signal
import socket
import subprocess  # nosec B404
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import uvicorn

from gesture_command.actions import LocalTokenStore
from gesture_command.api import create_app
from gesture_command.camera.devices import ensure_camera_authorization
from gesture_command.database import APP_DIR, DEFAULT_DB_PATH, Database
from gesture_command.engine_runtime import GestureEngine

PID_PATH = APP_DIR / "daemon.pid"
LOCK_PATH = APP_DIR / "daemon.lock"
LOG_PATH = APP_DIR / "daemon.log"


def run_daemon(database_path: str | Path = DEFAULT_DB_PATH) -> int:
    APP_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock_file = LOCK_PATH.open("a+")
    lock_acquired = False
    engine: GestureEngine | None = None
    try:
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            lock_acquired = True
        except OSError:
            print("Skeleton Engine daemon is already running", file=sys.stderr)
            return 2
        PID_PATH.write_text(f"{os.getpid()}\n", encoding="ascii")
        os.chmod(PID_PATH, 0o600)
        ensure_camera_authorization()
        database = Database(database_path)
        database.initialize()
        settings = database.get_settings()
        ensure_port_available(settings.api.host, settings.api.port)
        engine = GestureEngine(database)
        app = create_app(engine, database, token_store=LocalTokenStore(), manage_engine=False)
        engine.start()
        configuration = uvicorn.Config(
            app,
            host=settings.api.host,
            port=settings.api.port,
            log_level="info",
            access_log=False,
        )
        server = uvicorn.Server(configuration)
        server.run()
        return 0
    finally:
        if engine is not None:
            engine.close()
        if lock_acquired:
            PID_PATH.unlink(missing_ok=True)
            fcntl.flock(lock_file, fcntl.LOCK_UN)
        lock_file.close()


def ensure_port_available(host: str, port: int) -> None:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as candidate:
        candidate.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            candidate.bind((host, port))
        except OSError as exc:
            raise RuntimeError(f"local API port {host}:{port} is already in use") from exc


def daemon_command(database_path: str | Path, executable: str = sys.executable) -> list[str]:
    """Build a CLI command with global options before the daemon subcommand."""
    return [
        executable,
        "-m",
        "gesture_command",
        "--database",
        str(database_path),
        "daemon",
    ]


class DaemonController:
    def __init__(self, database_path: str | Path = DEFAULT_DB_PATH):
        self.database_path = Path(database_path).expanduser()

    def pid(self) -> int | None:
        try:
            value = int(PID_PATH.read_text(encoding="ascii").strip())
            os.kill(value, 0)
            return value
        except (OSError, ValueError):
            PID_PATH.unlink(missing_ok=True)
            return None

    def status(self) -> dict[str, Any]:
        pid = self.pid()
        database = Database(self.database_path)
        try:
            database.initialize()
            settings = database.get_settings()
        finally:
            database.close()
        api_status: dict[str, Any] | None = None
        port_conflict = False
        try:
            with urllib.request.urlopen(  # noqa: S310  # nosec B310
                f"http://{settings.api.host}:{settings.api.port}/api/status", timeout=0.75
            ) as response:
                candidate = json.loads(response.read(256_000))
                if isinstance(candidate, dict) and candidate.get("product") == "skeleton-engine":
                    api_status = candidate
                else:
                    port_conflict = True
        except (OSError, urllib.error.URLError, json.JSONDecodeError):
            pass
        return {
            "running": pid is not None,
            "pid": pid,
            "api": api_status,
            "port_conflict": port_conflict,
        }

    def start(self, timeout: float = 15.0) -> dict[str, Any]:
        if self.pid() is not None:
            return self.status()
        APP_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        environment = os.environ.copy()
        # Deliberately NOT setting OPENCV_AVFOUNDATION_SKIP_AUTH here. OpenCV must
        # not prompt from the capture worker thread, but forcing the variable on at
        # spawn time deadlocks a machine whose camera TCC is still "not_determined":
        # OpenCV refuses to ask, and nothing else in the daemon can grant it either.
        # ensure_camera_authorization() resolves the status on the main thread and
        # sets the variable in-process only once it is settled.
        environment.pop("OPENCV_AVFOUNDATION_SKIP_AUTH", None)
        with LOG_PATH.open("a", encoding="utf-8") as log:
            subprocess.Popen(  # noqa: S603  # nosec B603
                daemon_command(self.database_path),
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                start_new_session=True,
                close_fds=True,
                env=environment,
            )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            status_value = self.status()
            if status_value["running"] and status_value["api"] is not None:
                return status_value
            time.sleep(0.15)
        raise RuntimeError(f"daemon did not become ready; inspect {LOG_PATH}")

    def stop(self, timeout: float = 10.0) -> bool:
        pid = self.pid()
        if pid is None:
            return False
        os.kill(pid, signal.SIGTERM)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.pid() is None:
                return True
            time.sleep(0.1)
        raise TimeoutError(f"daemon {pid} did not stop within {timeout:.0f}s")
