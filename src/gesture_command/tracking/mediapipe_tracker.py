"""MediaPipe Hand Landmarker with safe model installation and stable short track IDs."""

from __future__ import annotations

import hashlib
import os
import tempfile
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gesture_command.config_models import TrackingSettings
from gesture_command.database import APP_DIR
from gesture_command.domain import Handedness, HandObservation
from gesture_command.gestures.geometry import palm_center

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)
MODEL_SHA256 = "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1"
DEFAULT_MODEL_PATH = APP_DIR / "models" / "hand_landmarker-float16-v1.task"


class ModelError(RuntimeError):
    pass


class ModelManager:
    def __init__(
        self,
        path: str | Path = DEFAULT_MODEL_PATH,
        url: str = MODEL_URL,
        sha256: str | None = None,
    ):
        self.path = Path(path).expanduser()
        self.url = url
        self.sha256 = sha256 if sha256 is not None else (MODEL_SHA256 if url == MODEL_URL else None)

    def ensure(self) -> Path:
        if self.path.exists() and self.valid(self.path):
            return self.path
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not self.url.startswith("https://"):
            raise ModelError("model URL must use HTTPS")
        request = urllib.request.Request(  # noqa: S310
            self.url, headers={"User-Agent": "SkeletonEngine/1.0"}
        )
        temporary_path: Path | None = None
        try:
            with urllib.request.urlopen(request, timeout=300) as response:  # noqa: S310  # nosec B310
                content_length = int(response.headers.get("Content-Length", "0"))
                if content_length and not 1_000_000 <= content_length <= 50_000_000:
                    raise ModelError(f"unexpected model size: {content_length}")
                with tempfile.NamedTemporaryFile(
                    dir=self.path.parent, prefix=".hand-model-", suffix=".tmp", delete=False
                ) as temporary:
                    temporary_path = Path(temporary.name)
                    digest = hashlib.sha256()
                    total = 0
                    while chunk := response.read(1024 * 1024):
                        total += len(chunk)
                        if total > 50_000_000:
                            raise ModelError("model exceeds 50 MB limit")
                        digest.update(chunk)
                        temporary.write(chunk)
                    temporary.flush()
                    os.fsync(temporary.fileno())
            if total < 1_000_000:
                raise ModelError("downloaded model is unexpectedly small")
            if self.sha256 and digest.hexdigest() != self.sha256:
                raise ModelError("downloaded model checksum mismatch")
            if temporary_path is None:
                raise ModelError("temporary model file was not created")
            os.chmod(temporary_path, 0o600)
            os.replace(temporary_path, self.path)
            return self.path
        except Exception as exc:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
            if isinstance(exc, ModelError):
                raise
            raise ModelError(f"cannot download hand model: {exc}") from exc

    def valid(self, path: Path) -> bool:
        if not 1_000_000 <= path.stat().st_size <= 50_000_000:
            return False
        if self.sha256:
            digest = hashlib.sha256()
            with path.open("rb") as model:
                for chunk in iter(lambda: model.read(1024 * 1024), b""):
                    digest.update(chunk)
            return digest.hexdigest() == self.sha256
        return True


@dataclass(slots=True)
class _PreviousTrack:
    track_id: str
    handedness: Handedness
    center: tuple[float, float, float]
    timestamp: float


class MediaPipeHandTracker:
    def __init__(
        self,
        settings: TrackingSettings,
        model_manager: ModelManager | None = None,
        landmarker: Any | None = None,
    ):
        self.settings = settings
        self.model_manager = model_manager or ModelManager()
        self._last_timestamp_ms = 0
        self._tracks: list[_PreviousTrack] = []
        self._track_counter = 0
        self._landmarker = landmarker or self._create_landmarker()

    def _create_landmarker(self) -> Any:
        try:
            import mediapipe as mp
            from mediapipe.tasks import python as mp_python
            from mediapipe.tasks.python import vision
        except Exception as exc:
            raise RuntimeError(
                "MediaPipe is unavailable; install with Python 3.11 or 3.12 on Apple Silicon"
            ) from exc
        model_path = self.model_manager.ensure()
        delegate = (
            mp_python.BaseOptions.Delegate.CPU
            if self.settings.delegate == "CPU"
            else mp_python.BaseOptions.Delegate.GPU
        )
        options = vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(model_path), delegate=delegate),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=self.settings.max_hands,
            min_hand_detection_confidence=self.settings.detection_confidence,
            min_hand_presence_confidence=self.settings.presence_confidence,
            min_tracking_confidence=self.settings.tracking_confidence,
        )
        self._mp = mp
        return vision.HandLandmarker.create_from_options(options)

    def process(self, bgr_frame: Any, captured_at: float | None = None) -> list[HandObservation]:
        import cv2

        captured_at = captured_at if captured_at is not None else time.monotonic()
        frame = bgr_frame
        height, width = frame.shape[:2]
        if width > self.settings.inference_width or height > self.settings.inference_height:
            frame = cv2.resize(
                frame,
                (self.settings.inference_width, self.settings.inference_height),
                interpolation=cv2.INTER_AREA,
            )
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_module: Any = getattr(self, "_mp", None)
        if mp_module is None:
            import mediapipe as imported_mediapipe

            mp_module = imported_mediapipe
        image = mp_module.Image(image_format=mp_module.ImageFormat.SRGB, data=rgb)
        timestamp_ms = max(self._last_timestamp_ms + 1, int(captured_at * 1000))
        self._last_timestamp_ms = timestamp_ms
        result = self._landmarker.detect_for_video(image, timestamp_ms)
        pending: list[tuple[tuple[tuple[float, float, float], ...], Handedness, float]] = []
        for index, raw_landmarks in enumerate(result.hand_landmarks):
            landmarks = tuple(
                (float(item.x), float(item.y), float(item.z)) for item in raw_landmarks
            )
            category = result.handedness[index][0]
            try:
                handedness = Handedness(str(category.category_name))
            except ValueError:
                handedness = Handedness.UNKNOWN
            pending.append((landmarks, handedness, float(category.score)))
        observations: list[HandObservation] = []
        used_tracks: set[str] = set()
        for landmarks, handedness, confidence in pending:
            provisional = HandObservation(landmarks, handedness, confidence, captured_at, "pending")
            center = palm_center(provisional)
            candidates = [
                track
                for track in self._tracks
                if track.track_id not in used_tracks
                and track.handedness == handedness
                and captured_at - track.timestamp <= 0.75
            ]
            nearest = min(
                candidates,
                key=lambda track: (
                    (track.center[0] - center[0]) ** 2 + (track.center[1] - center[1]) ** 2
                ),
                default=None,
            )
            if (
                nearest
                and ((nearest.center[0] - center[0]) ** 2 + (nearest.center[1] - center[1]) ** 2)
                ** 0.5
                <= 0.25
            ):
                track_id = nearest.track_id
            else:
                self._track_counter += 1
                track_id = f"{handedness.value.lower()}-{self._track_counter}"
            used_tracks.add(track_id)
            observations.append(
                HandObservation(landmarks, handedness, confidence, captured_at, track_id)
            )
        self._tracks = [
            _PreviousTrack(hand.track_id, hand.handedness, palm_center(hand), captured_at)
            for hand in observations
        ]
        return observations

    def close(self) -> None:
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None


def draw_landmarks(frame: Any, hands: list[HandObservation]) -> Any:
    import cv2

    connections = (
        (0, 1),
        (1, 2),
        (2, 3),
        (3, 4),
        (0, 5),
        (5, 6),
        (6, 7),
        (7, 8),
        (5, 9),
        (9, 10),
        (10, 11),
        (11, 12),
        (9, 13),
        (13, 14),
        (14, 15),
        (15, 16),
        (13, 17),
        (17, 18),
        (18, 19),
        (19, 20),
        (0, 17),
    )
    height, width = frame.shape[:2]
    for hand in hands:
        points = [(int(x * width), int(y * height)) for x, y, _ in hand.landmarks]
        for start, end in connections:
            cv2.line(frame, points[start], points[end], (78, 214, 162), 2, cv2.LINE_AA)
        for point in points:
            cv2.circle(frame, point, 3, (255, 255, 255), -1, cv2.LINE_AA)
    return frame
