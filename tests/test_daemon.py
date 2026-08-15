import socket

import pytest

from gesture_command.daemon.runner import ensure_port_available


def test_occupied_port_has_actionable_error() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        with pytest.raises(RuntimeError, match="already in use"):
            ensure_port_available("127.0.0.1", port)
