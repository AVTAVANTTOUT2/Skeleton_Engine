"""Normalized, smoothed continuous values derived from hand geometry."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from gesture_command.domain import HandObservation

Extractor = Callable[[HandObservation], tuple[float, bool]]


def _distance(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.dist(a, b)


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def _scale(hand: HandObservation) -> float:
    return max(_distance(hand.landmark(0), hand.landmark(9)), 1e-5)


def _pinch_distance(hand: HandObservation) -> tuple[float, bool]:
    value = _distance(hand.landmark(4), hand.landmark(8)) / (_scale(hand) * 1.7)
    return _clamp(value), True


def _hand_rotation(hand: HandObservation) -> tuple[float, bool]:
    wrist = hand.landmark(0)
    middle = hand.landmark(9)
    angle = math.atan2(middle[1] - wrist[1], middle[0] - wrist[0])
    return _clamp((angle + math.pi) / (2 * math.pi)), True


def _palm_height(hand: HandObservation) -> tuple[float, bool]:
    return _clamp(1.0 - hand.landmark(0)[1]), True


def _hand_spread(hand: HandObservation) -> tuple[float, bool]:
    value = _distance(hand.landmark(4), hand.landmark(20)) / (_scale(hand) * 3.0)
    return _clamp(value), True


def _fist_squeeze(hand: HandObservation) -> tuple[float, bool]:
    scale = _scale(hand)
    openness = (
        sum(
            _distance(hand.landmark(tip), hand.landmark(mcp)) / scale
            for tip, mcp in ((8, 5), (12, 9), (16, 13), (20, 17))
        )
        / 4
    )
    return _clamp(1.0 - openness / 1.35), True


@dataclass(slots=True)
class ContinuousChannel:
    """One stable 0..1 value with a configurable dead zone."""

    name: str
    smoothing: float = 0.3
    dead_zone: float = 0.02
    current: float = 0.0
    active: bool = False
    initialized: bool = False

    def update(self, raw: float, active: bool) -> float:
        raw = _clamp(raw)
        self.active = active
        if not active:
            return self.current
        if not self.initialized:
            self.current = raw
            self.initialized = True
            return self.current
        if abs(raw - self.current) <= self.dead_zone:
            return self.current
        alpha = _clamp(self.smoothing)
        self.current += alpha * (raw - self.current)
        return self.current


class ContinuousRecognizer:
    """Derive extensible continuous channels without firing discrete actions."""

    DEFAULT_EXTRACTORS: dict[str, Extractor] = {
        "pinch_distance": _pinch_distance,
        "hand_rotation": _hand_rotation,
        "palm_height": _palm_height,
        "hand_spread": _hand_spread,
        "fist_squeeze": _fist_squeeze,
    }

    def __init__(self) -> None:
        self._extractors: dict[str, Extractor] = dict(self.DEFAULT_EXTRACTORS)
        self._channels = {name: ContinuousChannel(name) for name in self._extractors}

    def add_channel(
        self,
        name: str,
        extractor: Extractor,
        *,
        smoothing: float = 0.3,
        dead_zone: float = 0.02,
    ) -> None:
        self._extractors[name] = extractor
        self._channels[name] = ContinuousChannel(name, smoothing, dead_zone)

    def update(self, hand: HandObservation) -> dict[str, float]:
        return {
            name: self._channels[name].update(*extractor(hand))
            for name, extractor in self._extractors.items()
        }

    def channels(self) -> dict[str, ContinuousChannel]:
        return dict(self._channels)
