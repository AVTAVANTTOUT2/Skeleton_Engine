"""macOS adapters isolated from the gesture engine."""

from gesture_command.macos.controller import MacOSController, PlatformError
from gesture_command.macos.screens import DisplayInfo, ScreenTopology

__all__ = ["DisplayInfo", "MacOSController", "PlatformError", "ScreenTopology"]
