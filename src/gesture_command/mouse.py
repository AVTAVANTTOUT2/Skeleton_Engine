"""Calibrated mouse, click, drag, and two-axis scroll state machine."""

from __future__ import annotations

import math
import statistics
from collections import deque
from typing import Protocol

from gesture_command.config_models import MouseSettings
from gesture_command.domain import HandObservation
from gesture_command.gestures.geometry import (
    MIDDLE_TIP,
    THUMB_TIP,
    WRIST,
    distance,
    extension_scores,
    palm_scale,
    pinch_ratio,
)
from gesture_command.macos.screens import ScreenTopology


class MouseBackend(Protocol):
    def move_pointer(self, x: float, y: float, *, dragging: bool = False) -> None: ...

    def click(self, button: str = "left", count: int = 1) -> None: ...

    def mouse_down(self, button: str = "left") -> None: ...

    def mouse_up(self, button: str = "left") -> None: ...

    def scroll(self, vertical: float = 0, horizontal: float = 0) -> None: ...

    def release_all(self) -> None: ...


class MouseController:
    def __init__(
        self,
        backend: MouseBackend,
        settings: MouseSettings,
        topology: ScreenTopology | None = None,
    ):
        self.backend = backend
        self.settings = settings
        self.topology = topology or ScreenTopology()
        self._points: deque[tuple[float, float]] = deque(maxlen=settings.tremor_window)
        self._smooth: tuple[float, float] | None = None
        self._velocity = (0.0, 0.0)
        self._last_timestamp = 0.0
        self._last_seen = 0.0
        self._left_pinching = False
        self._right_pinching = False
        self._pinch_started = 0.0
        self._dragging = False
        self._last_click_at = 0.0
        self._click_count = 0
        self._scroll_anchor: tuple[float, float] | None = None
        self._reactivate_since = 0.0
        self._active = False

    @property
    def dragging(self) -> bool:
        return self._dragging

    def update(self, hand: HandObservation) -> None:
        if (
            self.settings.control_hand != "Any"
            and hand.handedness.value != self.settings.control_hand
        ):
            return
        self._last_seen = hand.timestamp
        left_ratio = pinch_ratio(hand)
        right_ratio = distance(hand.landmarks[THUMB_TIP], hand.landmarks[MIDDLE_TIP]) / palm_scale(
            hand
        )
        if not self._active:
            if (
                left_ratio >= self.settings.click_pinch_exit
                and right_ratio >= self.settings.click_pinch_exit
            ):
                if self._reactivate_since == 0:
                    self._reactivate_since = hand.timestamp
                elif hand.timestamp - self._reactivate_since >= 0.25:
                    self._active = True
            else:
                self._reactivate_since = 0.0
            self._last_timestamp = hand.timestamp
            return
        scores = extension_scores(hand)
        scrolling = (
            scores["index"] > 0.7
            and scores["middle"] > 0.7
            and scores["ring"] < 0.45
            and scores["pinky"] < 0.45
            and not self._left_pinching
        )
        if scrolling:
            wrist = hand.landmarks[WRIST]
            if self._scroll_anchor is not None:
                dx = wrist[0] - self._scroll_anchor[0]
                dy = wrist[1] - self._scroll_anchor[1]
                if math.hypot(dx, dy) > self.settings.dead_zone:
                    factor = 900 * self.settings.scroll_speed
                    self.backend.scroll(vertical=-dy * factor, horizontal=-dx * factor)
            self._scroll_anchor = (wrist[0], wrist[1])
        else:
            self._scroll_anchor = None
            self._move(hand)
        self._update_left_pinch(left_ratio, hand.timestamp)
        self._update_right_pinch(right_ratio, hand.timestamp)
        self._last_timestamp = hand.timestamp

    def on_no_hand(self, now: float) -> None:
        if self._last_seen and (now - self._last_seen) * 1000 >= self.settings.hand_loss_release_ms:
            self.release("hand lost")

    def release(self, reason: str = "reset") -> None:
        del reason
        if self._dragging:
            self.backend.mouse_up("left")
        self.backend.release_all()
        self._dragging = False
        self._left_pinching = False
        self._right_pinching = False
        self._pinch_started = 0.0
        self._scroll_anchor = None
        self._smooth = None
        self._velocity = (0.0, 0.0)
        self._points.clear()
        self._active = False
        self._reactivate_since = 0.0

    def _move(self, hand: HandObservation) -> None:
        point = hand.landmarks[8]
        self._points.append((point[0], point[1]))
        median = (
            statistics.median(value[0] for value in self._points),
            statistics.median(value[1] for value in self._points),
        )
        if self._smooth is None:
            self._smooth = median
            return
        dt = max(1 / 120, min(0.2, hand.timestamp - self._last_timestamp))
        raw_velocity = ((median[0] - self._smooth[0]) / dt, (median[1] - self._smooth[1]) / dt)
        velocity_smoothing = self.settings.velocity_smoothing
        self._velocity = (
            self._velocity[0] * (1 - velocity_smoothing) + raw_velocity[0] * velocity_smoothing,
            self._velocity[1] * (1 - velocity_smoothing) + raw_velocity[1] * velocity_smoothing,
        )
        movement = math.hypot(median[0] - self._smooth[0], median[1] - self._smooth[1])
        if movement < self.settings.dead_zone:
            return
        gain = self.settings.speed * (
            1 + self.settings.acceleration * min(2.0, math.hypot(*self._velocity))
        )
        alpha = self.settings.smoothing
        smooth_x = self._smooth[0] + (median[0] - self._smooth[0]) * alpha * gain
        smooth_y = self._smooth[1] + (median[1] - self._smooth[1]) * alpha * gain
        prediction = self.settings.prediction_ms / 1000
        predicted_x = smooth_x + self._velocity[0] * prediction
        predicted_y = smooth_y + self._velocity[1] * prediction
        self._smooth = (smooth_x, smooth_y)
        zone = self.settings.active_zone
        normalized_x = (predicted_x - zone.left) / (zone.right - zone.left)
        normalized_y = (predicted_y - zone.top) / (zone.bottom - zone.top)
        sensitivity = self.settings.sensitivity
        normalized_x = 0.5 + (normalized_x - 0.5) * sensitivity
        normalized_y = 0.5 + (normalized_y - 0.5) * sensitivity
        normalized_x = max(0.0, min(1.0, normalized_x))
        normalized_y = max(0.0, min(1.0, normalized_y))
        x, y, width, height = self.topology.virtual_bounds
        screen_x = x + normalized_x * max(1.0, width - 1)
        screen_y = y + normalized_y * max(1.0, height - 1)
        self.backend.move_pointer(screen_x, screen_y, dragging=self._dragging)

    def _update_left_pinch(self, ratio: float, now: float) -> None:
        if not self._left_pinching and ratio <= self.settings.click_pinch_enter:
            self._left_pinching = True
            self._pinch_started = now
        elif self._left_pinching:
            held_ms = (now - self._pinch_started) * 1000
            if not self._dragging and held_ms >= self.settings.drag_hold_ms:
                self.backend.mouse_down("left")
                self._dragging = True
            if ratio >= self.settings.click_pinch_exit:
                if self._dragging:
                    self.backend.mouse_up("left")
                    self._dragging = False
                    self._click_count = 0
                else:
                    if now - self._last_click_at <= 0.45:
                        self._click_count = min(3, self._click_count + 1)
                    else:
                        self._click_count = 1
                    # Emit one physical click. macOS groups successive clicks itself;
                    # passing count=2 here would add two new clicks on the second pinch.
                    self.backend.click("left", 1)
                    self._last_click_at = now
                self._left_pinching = False
                self._pinch_started = 0.0

    def _update_right_pinch(self, ratio: float, now: float) -> None:
        if not self._right_pinching and ratio <= self.settings.click_pinch_enter:
            self._right_pinching = True
        elif self._right_pinching and ratio >= self.settings.click_pinch_exit:
            self.backend.click("right", 1)
            self._right_pinching = False
