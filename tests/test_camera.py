import sys
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

from gesture_command.camera import CameraWorker
from gesture_command.camera.capture import _READ_FAILURE_LIMIT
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


class EndlessCapture(FakeCapture):
    """A camera that keeps delivering, so timing does not hinge on frames running out."""

    def __init__(self, frame):
        super().__init__([])
        self._frame = frame

    def read(self):
        return (False, None) if self.released else (True, self._frame)


def test_camera_reconnects_and_returns_only_fresh_sequence() -> None:
    frame = np.zeros((20, 20, 3), dtype=np.uint8)
    captures = [FakeCapture([]), EndlessCapture(frame)]

    def opener(settings):
        return captures.pop(0) if captures else EndlessCapture(frame)

    worker = CameraWorker(CameraSettings(reconnect_seconds=0.1), opener=opener)
    worker.start()
    try:
        # The dead capture has to exhaust _READ_FAILURE_LIMIT empty reads before the
        # worker gives up on it, so allow for that budget plus the reconnect wait.
        budget = _READ_FAILURE_LIMIT * 0.02 + 1.0
        first = worker.read_latest(timeout=budget)
        assert first is not None
        second = worker.read_latest(after_sequence=first.sequence, timeout=1)
        assert second is not None and second.sequence > first.sequence
    finally:
        # The capture thread is non-daemon: leaking it on a failed assertion hangs
        # the whole run at interpreter exit instead of just failing this test.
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


def test_stop_releases_capture_only_on_worker_thread() -> None:
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    release_threads: list[str] = []

    class TrackingCapture(FakeCapture):
        def release(self) -> None:
            release_threads.append(threading.current_thread().name)
            super().release()

    worker = CameraWorker(
        CameraSettings(reconnect_seconds=0.5),
        opener=lambda _settings: TrackingCapture([frame] * 200),
    )
    worker.start()
    assert worker.read_latest(timeout=1) is not None
    worker.stop()
    assert release_threads
    assert all(name == "camera-capture" for name in release_threads)
    assert worker._thread is None  # noqa: SLF001


def test_permission_failure_is_not_reported_as_a_missing_device() -> None:
    from gesture_command.camera.devices import camera_error_message

    granted = camera_error_message("camera 0 did not open", authorization="authorized")
    assert granted == "CameraError: camera 0 did not open"

    for status in ("not_determined", "denied", "restricted"):
        message = camera_error_message("camera 0 did not open", authorization=status)
        assert message.startswith("CameraPermission"), status
        assert status in message


class SilentCapture(FakeCapture):
    """Opens successfully and never delivers a frame.

    This is how an OBS Virtual Camera with OBS not streaming behaves, and how a
    Continuity Camera behaves once the iPhone goes away. OpenCV logs nothing, so
    it is indistinguishable from a healthy camera until you notice no frames.
    """

    def __init__(self):
        super().__init__([])

    def read(self):
        return False, None


def test_a_camera_that_opens_but_never_delivers_is_named_as_such() -> None:
    worker = CameraWorker(
        CameraSettings(reconnect_seconds=0.1),
        opener=lambda _settings: SilentCapture(),
        first_frame_timeout=0.2,
    )
    worker.start()
    try:
        assert worker.read_latest(timeout=1.0) is None
        assert worker.error is not None
        assert "no frames" in worker.error
    finally:
        worker.stop()


def test_worker_falls_back_to_a_camera_that_actually_delivers() -> None:
    frame = np.zeros((20, 20, 3), dtype=np.uint8)
    opened: list[int] = []

    def opener(settings):
        opened.append(settings.index)
        # Index 0 is a silent virtual camera; index 1 is the real one.
        return SilentCapture() if settings.index == 0 else EndlessCapture(frame)

    worker = CameraWorker(
        CameraSettings(index=0, reconnect_seconds=0.1),
        opener=opener,
        candidates=[0, 1],
        first_frame_timeout=0.2,
    )
    worker.start()
    try:
        assert worker.read_latest(timeout=3.0) is not None
        assert opened[0] == 0, "the configured camera must be tried first"
        assert worker.active_index == 1
    finally:
        worker.stop()


def test_a_working_camera_is_never_rotated_away_from() -> None:
    frame = np.zeros((20, 20, 3), dtype=np.uint8)
    worker = CameraWorker(
        CameraSettings(index=0, reconnect_seconds=0.1),
        opener=lambda settings: EndlessCapture(frame),
        candidates=[0, 1, 2],
        first_frame_timeout=0.2,
    )
    worker.start()
    try:
        first = worker.read_latest(timeout=1.0)
        assert first is not None
        assert worker.read_latest(after_sequence=first.sequence, timeout=1.0) is not None
        assert worker.active_index == 0
    finally:
        worker.stop()
