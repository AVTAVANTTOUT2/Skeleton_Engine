import contextlib
import queue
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


def test_recognize_accepts_new_track_ids_after_prune(tmp_path) -> None:
    database = Database(tmp_path / "db.sqlite3")
    database.initialize()
    platform = FakePlatform(ScreenTopology(provider=Provider()))
    engine = GestureEngine(database, platform=platform)
    first = [make_hand({8}, handedness=Handedness.RIGHT, track_id="right-1")]
    engine._recognize(first)
    second = [make_hand({8}, handedness=Handedness.LEFT, track_id="left-2")]
    # Previously raised KeyError because _continuous was pruned into a plain dict.
    detections = engine._recognize(second)
    assert isinstance(detections, list)
    engine.close()


def _camera_error_after_start(tmp_path, monkeypatch, authorization: str) -> str:
    monkeypatch.setattr(
        "gesture_command.camera.devices.camera_authorization_status",
        lambda: authorization,
    )
    database = Database(tmp_path / "db.sqlite3")
    database.initialize()
    engine = GestureEngine(
        database,
        platform=FakePlatform(ScreenTopology(provider=Provider())),
        camera=BrokenCamera(),
        tracker=FakeTracker(),
    )
    engine.start()
    try:
        deadline = time.monotonic() + 1
        while engine.status()["last_error"] is None and time.monotonic() < deadline:
            time.sleep(0.01)
        return engine.status()["last_error"]
    finally:
        # The engine thread is non-daemon: leaking it on a failed assertion hangs
        # the whole run at interpreter exit instead of just failing this test.
        engine.close()


def test_engine_surfaces_camera_reconnect_error_in_status(tmp_path, monkeypatch) -> None:
    error = _camera_error_after_start(tmp_path, monkeypatch, "authorized")
    assert error == "CameraError: camera 0 unavailable; retrying"


def test_engine_blames_permissions_when_the_camera_is_not_authorised(tmp_path, monkeypatch) -> None:
    """An unauthorised camera fails exactly like a broken one; say which it is."""
    error = _camera_error_after_start(tmp_path, monkeypatch, "denied")
    assert error.startswith("CameraPermission (denied)")
    assert "System Settings" in error


def test_tutorial_mode_streams_a_verdict_for_every_gesture(tmp_path) -> None:
    """Tutorial feedback must reach the dashboard for poses that do *not* fire."""
    database = Database(tmp_path / "db.sqlite3")
    database.initialize()
    engine = GestureEngine(
        database,
        platform=FakePlatform(ScreenTopology(provider=Provider())),
        camera=FakeCamera(),
        tracker=FakeTracker(),
    )
    subscription = engine.event_bus.subscribe()
    engine.set_coaching_enabled(True)
    engine.start()
    received: list[dict] = []
    try:
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and not any(
            event["type"] == "coaching" for event in received
        ):
            with contextlib.suppress(queue.Empty):
                received.append(subscription.queue.get(timeout=0.05))
    finally:
        engine.close()

    coaching = [event for event in received if event["type"] == "coaching"]
    assert coaching, "tutorial mode published no coaching events"
    gestures = coaching[-1]["payload"]["gestures"]
    # The fake tracker holds a fist, so every static pose must carry a verdict —
    # including the ones that scored too low to be recognised.
    for name in ("fist", "open_palm", "peace", "thumbs_up", "pinch"):
        assert name in gestures, name
        assert gestures[name]["verdict"], name
        assert gestures[name]["advice"], name
    assert gestures["pinch"]["verdict"] == "reserved"
    assert "swipe_left" in gestures and gestures["swipe_left"]["kind"] == "dynamic"
