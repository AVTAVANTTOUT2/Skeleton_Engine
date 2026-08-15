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
