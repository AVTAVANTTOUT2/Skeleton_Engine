"""Compatibility exports for static recognition and geometry."""

from gesture_command.domain import HandObservation
from gesture_command.gestures.geometry import *  # noqa: F403
from gesture_command.gestures.static import DEFAULT_DEFINITIONS, StaticGestureRecognizer

GESTURE_DETECTORS = {definition.name: definition.detector for definition in DEFAULT_DEFINITIONS}


def recognize(hand: HandObservation, threshold: float = 0.6) -> tuple[str, float] | None:
    thresholds = {name: threshold for name in GESTURE_DETECTORS}
    detection = StaticGestureRecognizer().recognize(hand, thresholds)
    return (detection.name, detection.confidence) if detection else None


__all__ = ["GESTURE_DETECTORS", "StaticGestureRecognizer", "recognize"]
