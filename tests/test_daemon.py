import socket

import pytest

from gesture_command.daemon.runner import daemon_command, ensure_port_available


def test_occupied_port_has_actionable_error() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        with pytest.raises(RuntimeError, match="already in use"):
            ensure_port_available("127.0.0.1", port)


def test_detached_daemon_places_global_options_before_subcommand(tmp_path) -> None:
    assert daemon_command(tmp_path / "database.sqlite3", "python") == [
        "python",
        "-m",
        "gesture_command",
        "--database",
        str(tmp_path / "database.sqlite3"),
        "daemon",
    ]


def test_daemon_environment_lets_opencv_resolve_camera_authorization(monkeypatch) -> None:
    """Pre-setting OPENCV_AVFOUNDATION_SKIP_AUTH deadlocks a fresh TCC grant.

    With the variable already set, OpenCV refuses to request access; when the
    status is still ``not_determined`` nothing else can grant it either, so the
    camera never opens. ``ensure_camera_authorization`` sets it in-process, but
    only once the status is settled.
    """
    from gesture_command.daemon.runner import DaemonController

    captured: dict[str, object] = {}

    class FakePopen:
        def __init__(self, *args, **kwargs):
            captured["env"] = kwargs.get("env") or {}

    monkeypatch.setattr("gesture_command.daemon.runner.subprocess.Popen", FakePopen)
    monkeypatch.delenv("OPENCV_AVFOUNDATION_SKIP_AUTH", raising=False)
    supervisor = DaemonController()
    monkeypatch.setattr(supervisor, "pid", lambda: None)
    monkeypatch.setattr(supervisor, "status", lambda: {"running": True, "api": {}})
    supervisor.start(timeout=0.1)

    assert "OPENCV_AVFOUNDATION_SKIP_AUTH" not in captured["env"]
