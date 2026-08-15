import sys
import time
from types import SimpleNamespace

import numpy as np
import pytest

from gesture_command.camera import CameraWorker
from gesture_command.config_models import CameraSettings


class FakeCapture:
    def __init__(self, frames, opened=True):
        self.frames = list(frames)
        self.opened = opened
        self.released = False

    def isOpened(self):
        return self.opened and not self.released

    def read(self):
        if self.released or not self.frames:
            return False, None
        return True, self.frames.pop(0)

    def set(self, property_id, value):
        return True

    def release(self):
        self.released = True


def test_absent_camera_reports_error_without_busy_loop() -> None:
    attempts = 0

    def opener(settings):
        nonlocal attempts
        attempts += 1
        return FakeCapture([], opened=False)

    worker = CameraWorker(CameraSettings(reconnect_seconds=0.1), opener=opener)
    worker.start()
    time.sleep(0.24)
    worker.stop()
    assert worker.error
    assert 2 <= attempts <= 4


def test_camera_reconnects_and_returns_only_fresh_sequence() -> None:
    frame = np.zeros((20, 20, 3), dtype=np.uint8)
    captures = [FakeCapture([]), FakeCapture([frame] * 20)]

    def opener(settings):
        return captures.pop(0) if captures else FakeCapture([frame] * 20)

    worker = CameraWorker(CameraSettings(reconnect_seconds=0.1), opener=opener)
    worker.start()
    first = worker.read_latest(timeout=1)
    assert first is not None
    second = worker.read_latest(after_sequence=first.sequence, timeout=1)
    assert second is not None and second.sequence > first.sequence
    worker.stop()


def test_opencv_five_namespace_does_not_eagerly_require_cap_any(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_capture = FakeCapture([np.zeros((2, 2, 3), dtype=np.uint8)])
    fake_cv2 = SimpleNamespace(
        CAP_AVFOUNDATION=1200,
        CAP_PROP_FRAME_WIDTH=3,
        CAP_PROP_FRAME_HEIGHT=4,
        CAP_PROP_FPS=5,
        VideoCapture=lambda _index, _backend: fake_capture,
    )
    monkeypatch.setitem(sys.modules, "cv2", fake_cv2)
    worker = CameraWorker(CameraSettings())
    assert worker._open_cv(CameraSettings()) is fake_capture  # noqa: SLF001
