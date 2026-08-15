"""Compatibility exports for MediaPipe tracking."""

from gesture_command.domain import HandObservation
from gesture_command.tracking.mediapipe_tracker import MediaPipeHandTracker, draw_landmarks

Hand = HandObservation
HandTracker = MediaPipeHandTracker

__all__ = ["Hand", "HandTracker", "MediaPipeHandTracker", "draw_landmarks"]
