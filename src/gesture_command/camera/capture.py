"""Resilient single-owner camera capture with a latest-frame contract."""

from __future__ import annotations

import contextlib
import sys
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from gesture_command.config_models import CameraSettings

# Transient empty reads are common while AVFoundation reconfigures. Releasing the
# capture from another thread races OpenCV's Objective-C delegate and SIGSEGVs.
_READ_FAILURE_LIMIT = 45

FIRST_FRAME_TIMEOUT = 2.5
"""How long a freshly opened camera may stay silent before we disbelieve it.

A device that opens and never delivers is not a rare fault: an OBS Virtual Camera
with OBS not streaming behaves exactly like that, and so does a Continuity Camera
once the iPhone wanders off. OpenCV reports neither case — `isOpened()` is true
and `read()` just keeps returning False — so without this the engine sits on a
dead device forever, reopening it every couple of seconds.
"""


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
    def __init__(
        self,
        settings: CameraSettings,
        opener: Any | None = None,
        candidates: Sequence[int] | None = None,
        first_frame_timeout: float = FIRST_FRAME_TIMEOUT,
    ):
        self.settings = settings
        self._opener = opener or self._open_cv
        self._first_frame_timeout = first_frame_timeout
        # OpenCV's AVFoundation backend orders devices with the deprecated
        # devicesWithMediaType:, which need not match our discovery-session order,
        # and it cannot select by uniqueID at all. So the configured index is a
        # starting guess: if it turns out to be silent, work through the rest.
        self._candidates = list(candidates) if candidates else [settings.index]
        if settings.index in self._candidates:
            self._candidates.remove(settings.index)
        self._candidates.insert(0, settings.index)
        self._candidate_cursor = 0
        self._active_index = settings.index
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

    @property
    def active_index(self) -> int:
        """Device actually delivering frames, which may not be the configured one."""
        return self._active_index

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
        """Signal the capture thread to exit; release happens only on that thread."""
        self._stop.set()
        with self._condition:
            self._condition.notify_all()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=5.0)
            if thread.is_alive():
                self._error = "camera thread did not stop within five seconds"
            else:
                self._thread = None
        self._connected = False
        self._capture = None

    close = stop

    def _loop(self) -> None:
        while not self._stop.is_set():
            capture: CaptureHandle | None = None
            index = self._candidates[self._candidate_cursor % len(self._candidates)]
            delivered = False
            try:
                capture = self._opener(self.settings.model_copy(update={"index": index}))
                self._capture = capture
                if not capture.isOpened():
                    raise RuntimeError(f"camera {index} did not open")
                self._connected = True
                failures = 0
                opened_at = time.monotonic()
                while not self._stop.is_set():
                    success, image = capture.read()
                    captured_at = time.monotonic()
                    if not success or image is None:
                        failures += 1
                        if not delivered and captured_at - opened_at >= self._first_frame_timeout:
                            raise RuntimeError(
                                f"camera {index} opened but returned no frames within "
                                f"{self._first_frame_timeout:.1f}s; it may be a virtual "
                                f"camera with nothing streaming, or a Continuity Camera "
                                f"that is no longer available"
                            )
                        if failures >= _READ_FAILURE_LIMIT:
                            raise RuntimeError(f"camera {index} stopped returning frames")
                        self._stop.wait(0.02)
                        continue
                    failures = 0
                    if not delivered:
                        delivered = True
                        self._active_index = index
                        # Clear on the first real frame, not on open: a camera that
                        # opens and stays silent would otherwise erase its own error
                        # every reconnect and look healthy.
                        self._error = None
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
                self._capture = None
                if capture is not None:
                    with contextlib.suppress(Exception):
                        capture.release()
                # A device that never delivered is not worth retrying ahead of the
                # others; one that did is still the best guess after a hiccup.
                if not delivered:
                    self._candidate_cursor += 1
                # Frame pacing is per session: keeping the old average made a dead
                # camera keep reporting the FPS it had before it went quiet.
                self._last_frame_at = 0.0
                self._capture_fps = 0.0
            if not self._stop.is_set():
                self._stop.wait(self.settings.reconnect_seconds)

    @staticmethod
    def _open_cv(settings: CameraSettings) -> CaptureHandle:
        import cv2

        backend = getattr(cv2, "CAP_AVFOUNDATION", getattr(cv2, "CAP_ANY", 0))
        capture = cv2.VideoCapture(settings.index, backend)
        if not capture.isOpened():
            return capture
        # On Darwin, forcing width/height/fps after open often rebuilds the AVFoundation
        # session mid-flight and can SIGSEGV in CaptureDelegate. Prefer native frames.
        if sys.platform != "darwin":
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, settings.width)
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, settings.height)
            capture.set(cv2.CAP_PROP_FPS, settings.fps)
            if hasattr(cv2, "CAP_PROP_BUFFERSIZE"):
                capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        elif hasattr(cv2, "CAP_PROP_BUFFERSIZE"):
            with contextlib.suppress(Exception):
                capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return capture
