import time

import numpy as np

from gesture_command.camera.capture import CameraFrame
from gesture_command.database import Database
from gesture_command.domain import Handedness
from gesture_command.engine_runtime import GestureEngine
from gesture_command.macos.screens import DisplayInfo, ScreenTopology
from tests.helpers import FakePlatform, make_hand


class Provider:
    def displays(self):
        return [DisplayInfo(1, "Main", 0, 0, 1000, 800, 2000, 1600, 2, True)]


class FakeCamera:
    capture_fps = 30.0

    def __init__(self):
        self.sequence = 0
        self.stopped = False

    def start(self):
        self.stopped = False

    def read_latest(self, after_sequence=-1, timeout=0.5):
        if self.stopped:
            return None
        self.sequence += 1
        time.sleep(0.01)
        return CameraFrame(np.zeros((40, 40, 3), dtype=np.uint8), self.sequence, time.monotonic())

    def stop(self):
        self.stopped = True


class FakeTracker:
    def __init__(self):
        self.closed = False

    def process(self, frame, captured_at):
        return [make_hand(set(), timestamp=captured_at)]

    def close(self):
        self.closed = True


class BrokenCamera:
    capture_fps = 0.0
    error = "camera 0 unavailable; retrying"

    def start(self):
        pass

    def read_latest(self, after_sequence=-1, timeout=0.5):
        time.sleep(0.01)
        return None

    def stop(self):
        pass


def test_engine_runs_headless_and_stops_with_release(tmp_path) -> None:
    database = Database(tmp_path / "db.sqlite3")
    database.initialize()
    platform = FakePlatform(ScreenTopology(provider=Provider()))
    camera, tracker = FakeCamera(), FakeTracker()
    engine = GestureEngine(database, platform=platform, camera=camera, tracker=tracker)
    engine.start()
    deadline = time.monotonic() + 1
    while not engine.status()["running"] and time.monotonic() < deadline:
        time.sleep(0.01)
    assert engine.status()["running"]
    engine.pause("test")
    assert engine.status()["safety_mode"] == "paused"
    engine.close()
    assert not engine.status()["running"]
    assert tracker.closed
    assert ("release_all",) in platform.calls


def test_engine_loads_custom_two_hand_combinations(tmp_path) -> None:
    database = Database(tmp_path / "db.sqlite3")
    database.initialize()
    database.create_gesture(
        {
            "name": "both_fists_custom",
            "kind": "two_hand",
            "metadata": {"expression": "left:fist+right:fist"},
        }
    )
    platform = FakePlatform(ScreenTopology(provider=Provider()))
    engine = GestureEngine(database, platform=platform)
    hands = [
        make_hand(set(), handedness=Handedness.LEFT, track_id="left-1"),
        make_hand(set(), handedness=Handedness.RIGHT, track_id="right-1"),
    ]
    names = {detection.name for detection in engine._recognize(hands)}
    assert {"stop", "both_fists_custom"} <= names
    engine.close()


def test_engine_surfaces_camera_reconnect_error_in_status(tmp_path) -> None:
    database = Database(tmp_path / "db.sqlite3")
    database.initialize()
    platform = FakePlatform(ScreenTopology(provider=Provider()))
    engine = GestureEngine(
        database,
        platform=platform,
        camera=BrokenCamera(),
        tracker=FakeTracker(),
    )
    engine.start()
    deadline = time.monotonic() + 1
    while engine.status()["last_error"] is None and time.monotonic() < deadline:
        time.sleep(0.01)
    assert engine.status()["last_error"] == "CameraError: camera 0 unavailable; retrying"
    engine.close()
