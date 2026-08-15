"""Compatibility import for the resilient camera worker."""

from gesture_command.camera.capture import CameraFrame, CameraWorker

Camera = CameraWorker

__all__ = ["Camera", "CameraFrame", "CameraWorker"]
