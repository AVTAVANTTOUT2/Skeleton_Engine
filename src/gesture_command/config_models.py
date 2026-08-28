"""Validated runtime configuration models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class CameraSettings(StrictModel):
    index: int = Field(default=0, ge=0, le=32)
    unique_id: str | None = None
    width: int = Field(default=640, ge=160, le=3840)
    height: int = Field(default=480, ge=120, le=2160)
    fps: int = Field(default=30, ge=5, le=120)
    mirror: bool = True
    reconnect_seconds: float = Field(default=1.0, ge=0.1, le=30)


class TrackingSettings(StrictModel):
    delegate: Literal["CPU", "GPU"] = "CPU"
    max_hands: int = Field(default=2, ge=1, le=4)
    detection_confidence: float = Field(default=0.55, ge=0, le=1)
    presence_confidence: float = Field(default=0.55, ge=0, le=1)
    tracking_confidence: float = Field(default=0.55, ge=0, le=1)
    inference_width: int = Field(default=640, ge=160, le=1280)
    inference_height: int = Field(default=480, ge=120, le=960)


class ActiveZone(StrictModel):
    left: float = Field(default=0.15, ge=0, le=0.8)
    top: float = Field(default=0.12, ge=0, le=0.8)
    right: float = Field(default=0.85, ge=0.2, le=1)
    bottom: float = Field(default=0.88, ge=0.2, le=1)

    @model_validator(mode="after")
    def ordered(self) -> ActiveZone:
        if self.left >= self.right or self.top >= self.bottom:
            raise ValueError("active zone edges must be ordered")
        return self


class MouseSettings(StrictModel):
    enabled: bool = True
    control_hand: str = "Right"
    smoothing: float = Field(default=0.28, gt=0, le=1)
    velocity_smoothing: float = Field(default=0.35, ge=0, le=1)
    sensitivity: float = Field(default=1.0, gt=0, le=5)
    speed: float = Field(default=1.0, gt=0, le=5)
    acceleration: float = Field(default=0.35, ge=0, le=3)
    dead_zone: float = Field(default=0.006, ge=0, le=0.1)
    tremor_window: int = Field(default=5, ge=1, le=15)
    prediction_ms: float = Field(default=16, ge=0, le=80)
    active_zone: ActiveZone = Field(default_factory=ActiveZone)
    click_pinch_enter: float = Field(default=0.055, gt=0, le=0.25)
    click_pinch_exit: float = Field(default=0.085, gt=0, le=0.35)
    drag_hold_ms: int = Field(default=350, ge=100, le=2000)
    hand_loss_release_ms: int = Field(default=180, ge=50, le=2000)
    scroll_speed: float = Field(default=1.0, gt=0, le=10)

    @field_validator("control_hand")
    @classmethod
    def valid_hand(cls, value: str) -> str:
        if value not in {"Left", "Right", "Any"}:
            raise ValueError("control_hand must be Left, Right, or Any")
        return value

    @model_validator(mode="after")
    def click_hysteresis(self) -> MouseSettings:
        if self.click_pinch_enter >= self.click_pinch_exit:
            raise ValueError("click_pinch_enter must be lower than click_pinch_exit")
        return self


class SafetySettings(StrictModel):
    start_armed: bool = False
    arm_gesture: str = "open_palm"
    arm_dwell_ms: int = Field(default=700, ge=100, le=5000)
    disarm_gesture: str = "fist"
    disarm_dwell_ms: int = Field(default=1800, ge=100, le=5000)
    stop_dwell_ms: int = Field(default=1000, ge=300, le=5000)
    global_hotkey: str = "cmd+shift+g"
    # Frame-to-frame landmark motion, in palm widths, still counted as "holding a
    # pose". Measured at ~17 FPS with 1.5px of MediaPipe jitter: a motionless hand
    # reads ~0.046, steering the cursor ~0.14, a swipe ~0.5. The old 0.018 sat
    # below even a perfectly still hand, so static gestures were gated out.
    stability_threshold: float = Field(default=0.12, ge=0.001, le=1.0)
    hand_loss_disarm_ms: int = Field(default=8000, ge=100, le=60000)
    disarm_confidence: float = Field(default=0.85, ge=0.5, le=1.0)


class ApiSettings(StrictModel):
    host: str = "127.0.0.1"
    port: int = Field(default=8766, ge=1024, le=65535)
    require_token: bool = True
    allow_external_http_actions: bool = False
    preview_fps: int = Field(default=10, ge=1, le=30)

    @field_validator("host")
    @classmethod
    def safe_host(cls, value: str) -> str:
        if value not in {"127.0.0.1", "::1", "localhost"}:
            raise ValueError("public API binding requires an explicit unsupported-code change")
        return value


class RuntimeSettings(StrictModel):
    camera: CameraSettings = Field(default_factory=CameraSettings)
    tracking: TrackingSettings = Field(default_factory=TrackingSettings)
    mouse: MouseSettings = Field(default_factory=MouseSettings)
    safety: SafetySettings = Field(default_factory=SafetySettings)
    api: ApiSettings = Field(default_factory=ApiSettings)
    test_mode: bool = False
    show_landmarks: bool = True
    log_retention_days: int = Field(default=30, ge=1, le=3650)
