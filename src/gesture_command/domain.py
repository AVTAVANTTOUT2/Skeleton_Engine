"""Side-effect-free domain types shared by the engine and adapters."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any

Landmark = tuple[float, float, float]


class Handedness(StrEnum):
    LEFT = "Left"
    RIGHT = "Right"
    UNKNOWN = "Unknown"


@dataclass(frozen=True, slots=True)
class HandObservation:
    landmarks: tuple[Landmark, ...]
    handedness: Handedness
    confidence: float
    timestamp: float
    track_id: str

    def __post_init__(self) -> None:
        if len(self.landmarks) != 21:
            raise ValueError("a hand observation must contain exactly 21 landmarks")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("hand confidence must be between 0 and 1")

    def landmark(self, index: int) -> Landmark:
        return self.landmarks[index]


@dataclass(frozen=True, slots=True)
class GestureDetection:
    name: str
    confidence: float
    hand: Handedness | str
    track_ids: tuple[str, ...]
    timestamp: float
    kind: str = "static"
    metadata: dict[str, Any] = field(default_factory=dict)


class SafetyMode(StrEnum):
    DISARMED = "disarmed"
    ARMED = "armed"
    PAUSED = "paused"


@dataclass(frozen=True, slots=True)
class RoutedGesture:
    detection: GestureDetection
    fired: bool
    dwell_progress: float
    state: str
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class ActionResult:
    success: bool
    action_type: str
    started_at: float
    finished_at: float
    message: str = ""
    error: str | None = None
    output: str | None = None

    @property
    def latency_ms(self) -> float:
        return max(0.0, (self.finished_at - self.started_at) * 1000.0)


@dataclass(slots=True)
class EngineSnapshot:
    running: bool = False
    safety_mode: SafetyMode = SafetyMode.DISARMED
    test_mode: bool = False
    camera_index: int = 0
    camera_name: str = ""
    capture_fps: float = 0.0
    tracking_fps: float = 0.0
    hands_detected: int = 0
    cpu_percent: float = 0.0
    memory_mb: float = 0.0
    gesture_latency_ms: float = 0.0
    action_latency_ms: float = 0.0
    current_gesture: str | None = None
    confidence: float = 0.0
    current_app: str | None = None
    last_action: str | None = None
    last_error: str | None = None
    config_revision: int = 0

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["safety_mode"] = self.safety_mode.value
        return data
