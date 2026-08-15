import time

import pytest

from gesture_command.actions import (
    ActionExecutor,
    ActionSecurity,
    ActionSpec,
    contains_dangerous_definition,
)
from gesture_command.database import Database
from gesture_command.macos.screens import DisplayInfo, ScreenTopology
from tests.helpers import FakePlatform


class Provider:
    def displays(self):
        return [DisplayInfo(1, "Main", 0, 0, 1000, 800, 2000, 1600, 2, True)]


@pytest.fixture
def action_system(tmp_path):
    database = Database(tmp_path / "db.sqlite3")
    database.initialize()
    platform = FakePlatform(ScreenTopology(provider=Provider()))
    executor = ActionExecutor(database, platform, workers=2, queue_size=2)
    yield database, platform, executor
    executor.close()


def test_safe_actions_and_macro_are_executed_off_caller(action_system) -> None:
    database, platform, executor = action_system
    macro = database.create_macro(
        "Open Safari",
        [
            {"type": "keypress", "keys": "cmd+space"},
            {"type": "delay", "ms": 80},
            {"type": "text", "value": "Safari"},
        ],
        timeout_ms=1000,
    )
    action = database.create_action(
        "Macro",
        "macro",
        {"macro_id": macro["id"]},
        dangerous=False,
        approved=False,
    )
    started = time.monotonic()
    future = executor.submit_action_id(action["id"])
    assert time.monotonic() - started < 0.03
    assert future.result(timeout=2).success
    assert ("keypress", "cmd+space") in platform.calls
    assert ("text", "Safari") in platform.calls


def test_dangerous_action_requires_matching_explicit_approval(action_system) -> None:
    database, _, executor = action_system
    action = database.create_action(
        "Dangerous", "shell", {"command": "echo ok"}, dangerous=True, approved=False
    )
    with pytest.raises(PermissionError):
        executor.submit_action_id(action["id"])
    with pytest.raises(PermissionError):
        ActionSecurity.ensure_direct_test_allowed(ActionSpec(type="shell", command="echo ok"))


def test_test_mode_does_not_touch_platform(action_system) -> None:
    database, platform, executor = action_system
    action = database.create_action(
        "Copy", "keypress", {"keys": "cmd+c"}, dangerous=False, approved=False
    )
    executor.set_test_mode(True)
    result = executor.submit_action_id(action["id"]).result(timeout=1)
    assert result.success
    assert "would execute" in result.message
    assert not [call for call in platform.calls if call[0] == "keypress"]


def test_macro_timeout_releases_inputs(action_system) -> None:
    database, platform, executor = action_system
    macro = database.create_macro("Too slow", [{"type": "delay", "ms": 500}], timeout_ms=100)
    action = database.create_action(
        "Slow", "macro", {"macro_id": macro["id"]}, dangerous=False, approved=False
    )
    result = executor.submit_action_id(action["id"]).result(timeout=1)
    assert not result.success
    assert "Timeout" in (result.error or "")
    assert ("release_all",) in platform.calls


def test_external_http_is_blocked_by_default() -> None:
    security = ActionSecurity()
    with pytest.raises(PermissionError):
        security.ensure_http_allowed(ActionSpec(type="http", url="https://example.com"))


def test_import_scanner_finds_nested_executable_definitions() -> None:
    assert contains_dangerous_definition(
        {"macro_steps": [{"action_json": '{"type":"applescript","script":"return 1"}'}]}
    )
    assert not contains_dangerous_definition(
        {"actions": [{"type": "keypress", "config": {"keys": "cmd+t"}}]}
    )
