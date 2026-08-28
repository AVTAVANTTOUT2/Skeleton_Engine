import plistlib

from gesture_command.database import Database
from gesture_command.domain import GestureDetection, Handedness
from gesture_command.macos.screens import DisplayInfo, ScreenTopology
from gesture_command.macos.service import LABEL, launch_agent_payload
from gesture_command.profiles import ProfileRouter


def test_application_override_wins_over_global(tmp_path) -> None:
    database = Database(tmp_path / "db.sqlite3")
    database.initialize()
    global_action = database.create_action(
        "Switch app", "keypress", {"keys": "cmd+tab"}, dangerous=False, approved=False
    )
    safari_action = database.create_action(
        "New tab", "keypress", {"keys": "cmd+t"}, dangerous=False, approved=False
    )
    global_profile = next(item for item in database.list_profiles() if item["name"] == "Global")
    safari = database.create_profile("Safari", "com.apple.Safari", "Safari", 10)
    database.upsert_mapping(global_profile["id"], "peace", global_action["id"])
    database.upsert_mapping(safari["id"], "peace", safari_action["id"], {"hand": "Right"})
    router = ProfileRouter(database)
    gesture = GestureDetection("peace", 0.9, Handedness.RIGHT, ("right-1",), 1)
    action = router.route(gesture, application="Safari", bundle_id="com.apple.Safari", mode="armed")
    assert action["name"] == "New tab"


def test_screen_topology_next_display() -> None:
    class Provider:
        def displays(self):
            return [
                DisplayInfo(1, "Main", 0, 0, 100, 100, 200, 200, 2, True),
                DisplayInfo(2, "External", 100, -20, 200, 120, 200, 120, 1, False),
            ]

    topology = ScreenTopology(provider=Provider())
    assert topology.virtual_bounds == (0, -20, 300, 120)
    assert topology.next_display(1).display_id == 2
    assert topology.display_at(150, 0).display_id == 2


def test_launch_agent_is_per_user_and_never_root(tmp_path) -> None:
    payload = launch_agent_payload(tmp_path / "db.sqlite3")
    encoded = plistlib.dumps(payload)
    assert payload["Label"] == LABEL
    assert payload["RunAtLoad"] is True
    assert "UserName" not in payload
    assert b"daemon" in encoded
    assert b"sudo" not in encoded
    args = payload["ProgramArguments"]
    assert args[3:6] == ["--database", str(tmp_path / "db.sqlite3"), "daemon"]
