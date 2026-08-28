"""Custom gesture sample normalization and DTW comparison."""

from __future__ import annotations

import math
from collections.abc import Sequence

from gesture_command.domain import GestureDetection, HandObservation
from gesture_command.gestures.geometry import INDEX_MCP, PINKY_MCP, WRIST, palm_scale

NormalizedFrame = tuple[float, ...]


def normalize_observation(hand: HandObservation) -> NormalizedFrame:
    wrist = hand.landmarks[WRIST]
    scale = palm_scale(hand)
    across_x = hand.landmarks[INDEX_MCP][0] - hand.landmarks[PINKY_MCP][0]
    across_y = hand.landmarks[INDEX_MCP][1] - hand.landmarks[PINKY_MCP][1]
    rotation = -math.atan2(across_y, across_x)
    cosine, sine = math.cos(rotation), math.sin(rotation)
    values: list[float] = []
    mirror = -1.0 if hand.handedness.value == "Left" else 1.0
    for x, y, z in hand.landmarks:
        relative_x, relative_y = (x - wrist[0]) * mirror, y - wrist[1]
        rotated_x = relative_x * cosine - relative_y * sine
        rotated_y = relative_x * sine + relative_y * cosine
        values.extend((rotated_x / scale, rotated_y / scale, (z - wrist[2]) / scale))
    return tuple(values)


def normalize_sequence(
    sequence: Sequence[HandObservation], target_frames: int = 32
) -> tuple[NormalizedFrame, ...]:
    if len(sequence) < 2:
        raise ValueError("a recorded gesture needs at least two frames")
    frames = [normalize_observation(hand) for hand in sequence]
    if len(frames) == target_frames:
        return tuple(frames)
    result: list[NormalizedFrame] = []
    for output_index in range(target_frames):
        position = output_index * (len(frames) - 1) / max(target_frames - 1, 1)
        lower = int(math.floor(position))
        upper = min(len(frames) - 1, lower + 1)
        weight = position - lower
        result.append(
            tuple(
                frames[lower][index] * (1 - weight) + frames[upper][index] * weight
                for index in range(len(frames[0]))
            )
        )
    return tuple(result)


def dtw_distance(a: Sequence[NormalizedFrame], b: Sequence[NormalizedFrame]) -> float:
    if not a or not b:
        return math.inf
    previous = [math.inf] * (len(b) + 1)
    previous[0] = 0.0
    for frame_a in a:
        current = [math.inf] * (len(b) + 1)
        for index_b, frame_b in enumerate(b, start=1):
            pairs = zip(frame_a, frame_b, strict=True)
            cost = math.sqrt(sum((left - right) ** 2 for left, right in pairs) / len(frame_a))
            current[index_b] = cost + min(
                previous[index_b], current[index_b - 1], previous[index_b - 1]
            )
        previous = current
    return previous[-1] / (len(a) + len(b))


class RecordedGestureRecognizer:
    def __init__(self, match_threshold: float = 0.18):
        self.match_threshold = match_threshold
        self._samples: dict[str, list[tuple[NormalizedFrame, ...]]] = {}

    def add_sample(self, name: str, sequence: Sequence[HandObservation]) -> None:
        self._samples.setdefault(name, []).append(normalize_sequence(sequence))

    def add_normalized_sample(self, name: str, sequence: Sequence[Sequence[float]]) -> None:
        sample = tuple(tuple(float(value) for value in frame) for frame in sequence)
        if len(sample) < 2 or any(len(frame) != 63 for frame in sample):
            raise ValueError("normalized samples require at least two 63-value frames")
        self._samples.setdefault(name, []).append(sample)

    def recognize(self, sequence: Sequence[HandObservation]) -> GestureDetection | None:
        if not self._samples or len(sequence) < 2:
            return None
        candidate = normalize_sequence(sequence)
        scores: list[tuple[str, float]] = []
        for name, samples in self._samples.items():
            distance = min(dtw_distance(candidate, sample) for sample in samples)
            scores.append((name, distance))
        name, distance = min(scores, key=lambda item: item[1])
        if distance > self.match_threshold:
            return None
        hand = sequence[-1]
        confidence = max(0.0, min(1.0, 1 - distance / self.match_threshold))
        return GestureDetection(
            name,
            confidence,
            hand.handedness,
            (hand.track_id,),
            hand.timestamp,
            "custom",
            # See StaticGestureRecognizer.recognize: the handedness score is
            # reported, never multiplied into the gesture confidence.
            {"dtw_distance": distance, "hand_confidence": hand.confidence},
        )
