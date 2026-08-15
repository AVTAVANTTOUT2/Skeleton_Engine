"""Small-window trajectory recognition without an additional ML model."""

from __future__ import annotations

import math
from collections import defaultdict, deque
from dataclasses import dataclass

from gesture_command.domain import GestureDetection, HandObservation
from gesture_command.gestures.geometry import (
    palm_center,
    palm_scale,
    path_length,
    wrist_rotation,
)


@dataclass(frozen=True, slots=True)
class TrajectoryPoint:
    timestamp: float
    x: float
    y: float
    z: float
    scale: float
    rotation: float
    observation: HandObservation


class LandmarkHistory:
    def __init__(self, window_seconds: float = 1.4, max_frames: int = 90):
        self.window_seconds = window_seconds
        self.max_frames = max_frames
        self._tracks: dict[str, deque[TrajectoryPoint]] = defaultdict(
            lambda: deque(maxlen=max_frames)
        )

    def add(self, hand: HandObservation) -> tuple[TrajectoryPoint, ...]:
        center = palm_center(hand)
        point = TrajectoryPoint(
            hand.timestamp,
            center[0],
            center[1],
            center[2],
            palm_scale(hand),
            wrist_rotation(hand),
            hand,
        )
        track = self._tracks[hand.track_id]
        track.append(point)
        cutoff = hand.timestamp - self.window_seconds
        while track and track[0].timestamp < cutoff:
            track.popleft()
        return tuple(track)

    def get(self, track_id: str) -> tuple[TrajectoryPoint, ...]:
        return tuple(self._tracks.get(track_id, ()))

    def clear(self, track_id: str | None = None) -> None:
        if track_id is None:
            self._tracks.clear()
        else:
            self._tracks.pop(track_id, None)

    def expire(self, now: float) -> None:
        for track_id in list(self._tracks):
            if not self._tracks[track_id] or now - self._tracks[track_id][-1].timestamp > 2.0:
                del self._tracks[track_id]


class DynamicGestureRecognizer:
    def __init__(self, history: LandmarkHistory | None = None, cooldown_seconds: float = 0.8):
        self.history = history or LandmarkHistory()
        self.cooldown_seconds = cooldown_seconds
        self._last_fired: dict[tuple[str, str], float] = {}

    def update(self, hand: HandObservation) -> GestureDetection | None:
        points = self.history.add(hand)
        if len(points) < 5:
            return None
        raw_candidates = [
            self._recognize_circle(points),
            self._recognize_depth(points),
            self._recognize_rotation(points),
            self._recognize_linear(points),
        ]
        candidates: list[tuple[str, float, dict[str, float]]] = []
        for candidate in raw_candidates:
            if candidate is not None:
                candidates.append(candidate)
        if not candidates:
            return None
        name, confidence, metadata = max(candidates, key=lambda item: item[1])
        key = (hand.track_id, name)
        if hand.timestamp - self._last_fired.get(key, -math.inf) < self.cooldown_seconds:
            return None
        self._last_fired[key] = hand.timestamp
        self.history.clear(hand.track_id)
        return GestureDetection(
            name=name,
            confidence=confidence * hand.confidence,
            hand=hand.handedness,
            track_ids=(hand.track_id,),
            timestamp=hand.timestamp,
            kind="dynamic",
            metadata=metadata,
        )

    def _recognize_linear(
        self, points: tuple[TrajectoryPoint, ...]
    ) -> tuple[str, float, dict[str, float]] | None:
        start, end = points[0], points[-1]
        duration = end.timestamp - start.timestamp
        if duration < 0.18:
            return None
        xy = [(point.x, point.y) for point in points]
        path = path_length(xy)
        dx, dy = end.x - start.x, end.y - start.y
        displacement = math.hypot(dx, dy)
        if path < 0.23 or displacement < 0.23:
            return None
        linearity = displacement / max(path, 1e-6)
        dominance = max(abs(dx), abs(dy)) / max(min(abs(dx), abs(dy)), 0.015)
        if linearity < 0.70 or dominance < 1.65:
            return None
        speed = displacement / duration
        horizontal = abs(dx) > abs(dy)
        if speed >= 0.34 and duration <= 0.9:
            if horizontal:
                name = "swipe_right" if dx > 0 else "swipe_left"
            else:
                name = "swipe_down" if dy > 0 else "swipe_up"
        elif 0.40 <= duration <= 1.4:
            if horizontal:
                name = "move_left_right" if dx > 0 else "move_right_left"
            else:
                name = "lower_hand" if dy > 0 else "raise_hand"
        else:
            return None
        confidence = min(0.98, 0.48 + 0.28 * linearity + 0.24 * min(1.0, speed / 0.7))
        return (
            name,
            confidence,
            {
                "dx": dx,
                "dy": dy,
                "duration": duration,
                "linearity": linearity,
            },
        )

    def _recognize_circle(
        self, points: tuple[TrajectoryPoint, ...]
    ) -> tuple[str, float, dict[str, float]] | None:
        if len(points) < 10 or points[-1].timestamp - points[0].timestamp < 0.45:
            return None
        xy = [(point.x, point.y) for point in points]
        center_x = sum(point[0] for point in xy) / len(xy)
        center_y = sum(point[1] for point in xy) / len(xy)
        radii = [math.hypot(x - center_x, y - center_y) for x, y in xy]
        mean_radius = sum(radii) / len(radii)
        if not 0.045 <= mean_radius <= 0.32:
            return None
        radial_variation = (
            math.sqrt(sum((radius - mean_radius) ** 2 for radius in radii) / len(radii))
            / mean_radius
        )
        closure = math.hypot(xy[-1][0] - xy[0][0], xy[-1][1] - xy[0][1])
        angles = [math.atan2(y - center_y, x - center_x) for x, y in xy]
        rotation = 0.0
        for previous, current in zip(angles, angles[1:], strict=False):
            delta = current - previous
            if delta > math.pi:
                delta -= 2 * math.pi
            elif delta < -math.pi:
                delta += 2 * math.pi
            rotation += delta
        if abs(rotation) < 4.7 or closure > mean_radius * 1.45 or radial_variation > 0.55:
            return None
        # Image Y grows downward, so positive mathematical rotation appears clockwise.
        name = "circle_clockwise" if rotation > 0 else "circle_counterclockwise"
        confidence = min(
            0.97,
            0.55
            + 0.2 * min(1.0, abs(rotation) / (2 * math.pi))
            + 0.15 * (1 - radial_variation)
            + 0.1 * max(0.0, 1 - closure / mean_radius),
        )
        return name, confidence, {"rotation_radians": rotation, "radius": mean_radius}

    def _recognize_depth(
        self, points: tuple[TrajectoryPoint, ...]
    ) -> tuple[str, float, dict[str, float]] | None:
        duration = points[-1].timestamp - points[0].timestamp
        if not 0.25 <= duration <= 1.2:
            return None
        start_scale = sum(point.scale for point in points[:3]) / min(3, len(points))
        end_scale = sum(point.scale for point in points[-3:]) / min(3, len(points))
        change = (end_scale - start_scale) / max(start_scale, 1e-5)
        xy_shift = math.hypot(points[-1].x - points[0].x, points[-1].y - points[0].y)
        if abs(change) < 0.24 or xy_shift > 0.18:
            return None
        name = "push" if change > 0 else "pull"
        confidence = min(0.96, 0.58 + 0.38 * min(1.0, abs(change) / 0.55))
        return name, confidence, {"scale_change": change, "duration": duration}

    def _recognize_rotation(
        self, points: tuple[TrajectoryPoint, ...]
    ) -> tuple[str, float, dict[str, float]] | None:
        duration = points[-1].timestamp - points[0].timestamp
        if not 0.25 <= duration <= 1.2:
            return None
        delta = points[-1].rotation - points[0].rotation
        if delta > math.pi:
            delta -= 2 * math.pi
        elif delta < -math.pi:
            delta += 2 * math.pi
        center_shift = math.hypot(points[-1].x - points[0].x, points[-1].y - points[0].y)
        if abs(delta) < 0.75 or center_shift > 0.14:
            return None
        confidence = min(0.94, 0.58 + 0.36 * min(1.0, abs(delta) / 1.5))
        return "wrist_rotate", confidence, {"rotation_radians": delta, "duration": duration}
