"""Small-window trajectory recognition without an additional ML model."""

from __future__ import annotations

import math
from collections import defaultdict, deque
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from gesture_command.domain import GestureDetection, HandObservation
from gesture_command.gestures.geometry import (
    palm_center,
    palm_scale,
    path_length,
    wrist_rotation,
)

SWIPE_MAX_DURATION = 0.9
"""Longest burst still read as a swipe rather than a slow directional drag."""

SWIPE_MIN_SPEED = 0.34
"""Frame-normalised speed separating a flick from a deliberate slow drag."""

RETURN_STROKE_SECONDS = 1.6
"""How long after a directional gesture its mirror image is treated as the hand
travelling home rather than as a new command."""

#: Directional gestures you cannot perform twice without moving back in between.
#: Circles are deliberately absent: they need no return stroke, so clockwise
#: followed by anticlockwise really is two commands.
OPPOSITE_GESTURES = {
    "swipe_left": "swipe_right",
    "swipe_right": "swipe_left",
    "swipe_up": "swipe_down",
    "swipe_down": "swipe_up",
    "move_left_right": "move_right_left",
    "move_right_left": "move_left_right",
    "raise_hand": "lower_hand",
    "lower_hand": "raise_hand",
    "push": "pull",
    "pull": "push",
}


def _peak_speed(points: Sequence[TrajectoryPoint]) -> float:
    """Fastest segment in the window, used to rule out a burst inside a drag."""
    fastest = 0.0
    for previous, current in zip(points, points[1:], strict=False):
        dt = current.timestamp - previous.timestamp
        if dt <= 0:
            continue
        step = math.hypot(current.x - previous.x, current.y - previous.y)
        fastest = max(fastest, step / dt)
    return fastest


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
        self._last_fired: dict[str, tuple[str, float]] = {}
        self.last_linear: dict[str, Any] | None = None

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
        # Refractory is per hand, not per gesture name: a per-name cooldown let a
        # swipe and the return stroke that undoes it both through.
        previous_name, previous_at = self._last_fired.get(hand.track_id, ("", -math.inf))
        elapsed = hand.timestamp - previous_at
        if elapsed < self.cooldown_seconds:
            return None
        if elapsed < RETURN_STROKE_SECONDS and OPPOSITE_GESTURES.get(previous_name) == name:
            return None
        self._last_fired[hand.track_id] = (name, hand.timestamp)
        self.history.clear(hand.track_id)
        return GestureDetection(
            name=name,
            confidence=confidence,
            hand=hand.handedness,
            track_ids=(hand.track_id,),
            timestamp=hand.timestamp,
            kind="dynamic",
            # See StaticGestureRecognizer.recognize: the handedness score is
            # reported, never multiplied into the gesture confidence.
            metadata={**metadata, "hand_confidence": hand.confidence},
        )

    def _recognize_linear(
        self, points: tuple[TrajectoryPoint, ...]
    ) -> tuple[str, float, dict[str, float]] | None:
        """Read a swipe from the end of the track, slower drags from the whole track.

        A swipe is a short burst performed by a hand that is *already* on camera —
        in cursor mode it never leaves. Measuring start-to-end across the full 1.4s
        history therefore always reported a duration past the 0.9s swipe budget, so
        every swipe degraded into ``move_left_right``/``raise_hand``, which no
        profile maps. Score the trailing sub-windows that fit the budget first.
        """
        best: tuple[str, float, dict[str, float]] | None = None
        for start_index in range(len(points) - 1):
            window = points[start_index:]
            if window[-1].timestamp - window[0].timestamp > SWIPE_MAX_DURATION:
                continue
            if len(window) < 3:
                break
            candidate = self._linear_candidate(window)
            if candidate is None or not candidate[0].startswith("swipe_"):
                continue
            if best is None or candidate[1] > best[1]:
                best = candidate
        fallback = self._linear_candidate(points)
        # Record the whole-stroke view: it is the one that matches what the user
        # thinks they just did, even when a shorter window won the classification.
        self.last_linear = self.measure_linear(points)
        if best is not None:
            self.last_linear = {**self.last_linear, "outcome": best[0], "won_in_subwindow": True}
        return best if best is not None else fallback

    def measure_linear(self, points: tuple[TrajectoryPoint, ...]) -> dict[str, Any]:
        """Every quantity the linear gates look at, plus which one decided.

        Kept as data rather than control flow so tutorial mode can say "that was
        0.7 units/s, above the 0.34 swipe threshold, so it became swipe_down"
        instead of leaving the user to guess why brightness never moved.
        """
        start, end = points[0], points[-1]
        duration = end.timestamp - start.timestamp
        xy = [(point.x, point.y) for point in points]
        path = path_length(xy)
        dx, dy = end.x - start.x, end.y - start.y
        displacement = math.hypot(dx, dy)
        linearity = displacement / max(path, 1e-6)
        dominance = max(abs(dx), abs(dy)) / max(min(abs(dx), abs(dy)), 0.015)
        speed = displacement / duration if duration > 0 else 0.0
        peak = _peak_speed(points)
        horizontal = abs(dx) > abs(dy)
        measured: dict[str, Any] = {
            "duration": round(duration, 3),
            "path": round(path, 3),
            "displacement": round(displacement, 3),
            "linearity": round(linearity, 3),
            "dominance": round(dominance, 2),
            "speed": round(speed, 3),
            "peak_speed": round(peak, 3),
            "axis": "horizontal" if horizontal else "vertical",
            "swipe_speed_threshold": SWIPE_MIN_SPEED,
            "outcome": None,
            "rejected_by": None,
        }
        if duration < 0.18:
            measured["rejected_by"] = "duration_too_short"
            return measured
        if path < 0.23 or displacement < 0.23:
            measured["rejected_by"] = "displacement"
            return measured
        if linearity < 0.70:
            measured["rejected_by"] = "linearity"
            return measured
        if dominance < 1.65:
            measured["rejected_by"] = "dominance"
            return measured
        if speed >= SWIPE_MIN_SPEED and duration <= SWIPE_MAX_DURATION:
            if horizontal:
                measured["outcome"] = "swipe_right" if dx > 0 else "swipe_left"
            else:
                measured["outcome"] = "swipe_down" if dy > 0 else "swipe_up"
        elif 0.40 <= duration <= 1.4 and peak < SWIPE_MIN_SPEED:
            # A slow drag has to be slow the whole way through. Averaging speed over
            # the window let an accelerating swipe read as a drag and fire first,
            # clearing the history before the swipe window could ever qualify.
            if horizontal:
                measured["outcome"] = "move_left_right" if dx > 0 else "move_right_left"
            else:
                measured["outcome"] = "lower_hand" if dy > 0 else "raise_hand"
        else:
            measured["rejected_by"] = "too_fast_for_a_drag" if peak >= SWIPE_MIN_SPEED else "timing"
        return measured

    def _linear_candidate(
        self, points: tuple[TrajectoryPoint, ...]
    ) -> tuple[str, float, dict[str, float]] | None:
        measured = self.measure_linear(points)
        name = measured["outcome"]
        if name is None:
            return None
        start, end = points[0], points[-1]
        dx, dy = end.x - start.x, end.y - start.y
        duration = end.timestamp - start.timestamp
        linearity = float(measured["linearity"])
        speed = float(measured["speed"])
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
