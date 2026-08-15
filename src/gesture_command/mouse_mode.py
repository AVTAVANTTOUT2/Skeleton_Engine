"""Compatibility export for calibrated mouse control."""

from gesture_command.mouse import MouseController

MouseMode = MouseController

__all__ = ["MouseController", "MouseMode"]
