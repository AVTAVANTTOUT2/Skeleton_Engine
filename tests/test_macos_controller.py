import sys
from types import SimpleNamespace

import pytest

from gesture_command.macos.controller import MacOSController
from gesture_command.macos.screens import DisplayInfo, ScreenTopology


class Provider:
    def displays(self):
        return [DisplayInfo(1, "Main", 0, 0, 1000, 800, 1000, 800, 1, True)]


def test_input_monitoring_permission_uses_preflight_and_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    quartz = SimpleNamespace(
        CGPreflightListenEventAccess=lambda: calls.append("preflight") or True,
        CGRequestListenEventAccess=lambda: calls.append("request") or False,
    )
    monkeypatch.setitem(sys.modules, "Quartz", quartz)
    controller = MacOSController(ScreenTopology(provider=Provider()))
    assert controller.input_monitoring_trusted() is True
    assert controller.input_monitoring_trusted(prompt=True) is False
    assert calls == ["preflight", "request"]
