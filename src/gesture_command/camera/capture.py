"""Resilient single-owner camera capture with a latest-frame contract."""

from __future__ import annotations

import contextlib
import threading
import time
from dataclasses import dataclass
from typing import Any, Protocol

from gesture_command.config_models import CameraSettings


class CaptureHandle(Protocol):
    def isOpened(self) -> bool: ...
    def read(self) -> tuple[bool, Any]: ...
    def set(self, property_id: int, value: float) -> bool: ...
    def release(self) -> None: ...


@dataclass(frozen=True, slots=True)
class CameraFrame:
    image: Any
    sequence: int
    captured_at: float


class CameraWorker:
    def __init__(self, settings: CameraSettings, opener: Any | None = None):
        self.settings = settings
        self._opener = opener or self._open_cv
        self._condition = threading.Condition()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._capture: CaptureHandle | None = None
        self._latest: CameraFrame | None = None
        self._sequence = 0
        self._error: str | None = None
        self._connected = False
        self._capture_fps = 0.0
        self._last_frame_at = 0.0

    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def error(self) -> str | None:
        return self._error

    @property
    def capture_fps(self) -> float:
        return self._capture_fps

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="camera-capture", daemon=False)
        self._thread.start()

    def read_latest(self, after_sequence: int = -1, timeout: float = 0.5) -> CameraFrame | None:
        deadline = time.monotonic() + max(0.0, timeout)
        with self._condition:
            while not self._stop.is_set():
                if self._latest is not None and self._latest.sequence > after_sequence:
                    return self._latest
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._condition.wait(remaining)
        return None

    def stop(self) -> None:
        self._stop.set()
        with self._condition:
            self._condition.notify_all()
        capture = self._capture
        if capture is not None:
            with contextlib.suppress(Exception):
                capture.release()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            if self._thread.is_alive():
                self._error = "camera thread did not stop within three seconds"
            else:
                self._thread = None
        self._connected = False

    close = stop

    def _loop(self) -> None:
        while not self._stop.is_set():
            capture: CaptureHandle | None = None
            try:
                capture = self._opener(self.settings)
                self._capture = capture
                if not capture.isOpened():
                    raise RuntimeError(f"camera {self.settings.index} did not open")
                self._connected = True
                self._error = None
                failures = 0
                while not self._stop.is_set():
                    success, image = capture.read()
                    captured_at = time.monotonic()
                    if not success or image is None:
                        failures += 1
                        if failures >= 5:
                            raise RuntimeError("camera stopped returning frames")
                        self._stop.wait(0.02)
                        continue
                    failures = 0
                    if self._last_frame_at:
                        instantaneous = 1 / max(1e-6, captured_at - self._last_frame_at)
                        self._capture_fps = (
                            instantaneous
                            if self._capture_fps == 0
                            else 0.9 * self._capture_fps + 0.1 * instantaneous
                        )
                    self._last_frame_at = captured_at
                    with self._condition:
                        self._sequence += 1
                        self._latest = CameraFrame(image, self._sequence, captured_at)
                        self._condition.notify_all()
            except Exception as exc:
                self._connected = False
                self._error = str(exc)
            finally:
                if capture is not None:
                    with contextlib.suppress(Exception):
                        capture.release()
                self._capture = None
            if not self._stop.is_set():
                self._stop.wait(self.settings.reconnect_seconds)

    @staticmethod
    def _open_cv(settings: CameraSettings) -> CaptureHandle:
        import cv2

        backend = getattr(cv2, "CAP_AVFOUNDATION", getattr(cv2, "CAP_ANY", 0))
        capture = cv2.VideoCapture(settings.index, backend)
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, settings.width)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, settings.height)
        capture.set(cv2.CAP_PROP_FPS, settings.fps)
        if hasattr(cv2, "CAP_PROP_BUFFERSIZE"):
            capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return capture
