"""Normalized hand geometry primitives."""

from __future__ import annotations

import math
from collections.abc import Sequence

from gesture_command.domain import HandObservation, Landmark

WRIST = 0
THUMB_CMC, THUMB_MCP, THUMB_IP, THUMB_TIP = 1, 2, 3, 4
INDEX_MCP, INDEX_PIP, INDEX_DIP, INDEX_TIP = 5, 6, 7, 8
MIDDLE_MCP, MIDDLE_PIP, MIDDLE_DIP, MIDDLE_TIP = 9, 10, 11, 12
RING_MCP, RING_PIP, RING_DIP, RING_TIP = 13, 14, 15, 16
PINKY_MCP, PINKY_PIP, PINKY_DIP, PINKY_TIP = 17, 18, 19, 20

FINGER_JOINTS = {
    "index": (INDEX_MCP, INDEX_PIP, INDEX_DIP, INDEX_TIP),
    "middle": (MIDDLE_MCP, MIDDLE_PIP, MIDDLE_DIP, MIDDLE_TIP),
    "ring": (RING_MCP, RING_PIP, RING_DIP, RING_TIP),
    "pinky": (PINKY_MCP, PINKY_PIP, PINKY_DIP, PINKY_TIP),
}


def distance(a: Landmark, b: Landmark, dimensions: int = 3) -> float:
    return math.sqrt(sum((a[index] - b[index]) ** 2 for index in range(dimensions)))


def angle(a: Landmark, b: Landmark, c: Landmark) -> float:
    """Angle ABC in degrees."""
    ba = tuple(a[index] - b[index] for index in range(3))
    bc = tuple(c[index] - b[index] for index in range(3))
    ba_norm = math.sqrt(sum(value * value for value in ba))
    bc_norm = math.sqrt(sum(value * value for value in bc))
    if ba_norm < 1e-9 or bc_norm < 1e-9:
        return 0.0
    cosine = sum(ba[index] * bc[index] for index in range(3)) / (ba_norm * bc_norm)
    return math.degrees(math.acos(max(-1.0, min(1.0, cosine))))


def palm_scale(hand: HandObservation) -> float:
    lm = hand.landmarks
    length = distance(lm[WRIST], lm[MIDDLE_MCP])
    width = distance(lm[INDEX_MCP], lm[PINKY_MCP])
    return max(1e-4, (length + width) / 2.0)


def palm_center(hand: HandObservation) -> Landmark:
    indices = (WRIST, INDEX_MCP, MIDDLE_MCP, RING_MCP, PINKY_MCP)
    return tuple(
        sum(hand.landmarks[index][axis] for index in indices) / len(indices) for axis in range(3)
    )  # type: ignore[return-value]


def finger_extension(hand: HandObservation, finger: str) -> float:
    """Orientation-independent extension score from 0 (curled) to 1 (straight)."""
    lm = hand.landmarks
    if finger == "thumb":
        straightness = _range_score(angle(lm[THUMB_MCP], lm[THUMB_IP], lm[THUMB_TIP]), 115, 165)
        spread = distance(lm[THUMB_TIP], lm[INDEX_MCP]) / palm_scale(hand)
        return max(0.0, min(1.0, 0.65 * straightness + 0.35 * _range_score(spread, 0.7, 1.25)))
    mcp, pip, dip, tip = FINGER_JOINTS[finger]
    pip_angle = angle(lm[mcp], lm[pip], lm[dip])
    dip_angle = angle(lm[pip], lm[dip], lm[tip])
    straightness = (_range_score(pip_angle, 105, 165) + _range_score(dip_angle, 105, 165)) / 2
    reach = distance(lm[WRIST], lm[tip]) / max(distance(lm[WRIST], lm[pip]), 1e-5)
    return max(0.0, min(1.0, 0.75 * straightness + 0.25 * _range_score(reach, 1.05, 1.35)))


def extension_scores(hand: HandObservation) -> dict[str, float]:
    return {name: finger_extension(hand, name) for name in ("thumb", *FINGER_JOINTS)}


def pinch_ratio(hand: HandObservation) -> float:
    return distance(hand.landmarks[THUMB_TIP], hand.landmarks[INDEX_TIP]) / palm_scale(hand)


def wrist_rotation(hand: HandObservation) -> float:
    lm = hand.landmarks
    dx = lm[INDEX_MCP][0] - lm[PINKY_MCP][0]
    dy = lm[INDEX_MCP][1] - lm[PINKY_MCP][1]
    return math.atan2(dy, dx)


def mean_landmark_motion(previous: HandObservation, current: HandObservation) -> float:
    scale = max(palm_scale(current), 1e-5)
    return (
        sum(
            distance(previous.landmarks[index], current.landmarks[index], dimensions=2) / scale
            for index in range(21)
        )
        / 21
    )


def path_length(points: Sequence[tuple[float, float]]) -> float:
    pairs = zip(points, points[1:], strict=False)
    return sum(distance((*a, 0.0), (*b, 0.0), dimensions=2) for a, b in pairs)


def _range_score(value: float, low: float, high: float) -> float:
    if value <= low:
        return 0.0
    if value >= high:
        return 1.0
    return (value - low) / (high - low)
