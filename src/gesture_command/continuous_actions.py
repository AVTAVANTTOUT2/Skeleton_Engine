"""Rate-limited adapters from continuous channels to safe macOS controls."""

from __future__ import annotations

import time
from typing import Any, Protocol


class ContinuousPlatform(Protocol):
    def media(self, command: str, value: float | None = None) -> None: ...

    def mouse_scroll(self, dx: float, dy: float) -> None: ...

    def system_action(self, name: str) -> None: ...


class ContinuousAction:
    def __init__(
        self,
        platform: ContinuousPlatform,
        *,
        update_interval_ms: float = 100,
        invert: bool = False,
        minimum_delta: float = 0.03,
    ) -> None:
        self.platform = platform
        self.update_interval = update_interval_ms / 1000
        self.invert = invert
        self.minimum_delta = minimum_delta
        self._last_at = 0.0
        self._last_value: float | None = None

    def execute(self, value: float) -> bool:
        value = max(0.0, min(1.0, 1.0 - value if self.invert else value))
        now = time.monotonic()
        if now - self._last_at < self.update_interval:
            return False
        old = self._last_value
        if old is not None and abs(value - old) < self.minimum_delta:
            return False
        self._apply(value, old)
        self._last_at = now
        self._last_value = value
        return True

    def _apply(self, value: float, old_value: float | None) -> None:
        raise NotImplementedError


class VolumeAction(ContinuousAction):
    def _apply(self, value: float, old_value: float | None) -> None:
        self.platform.media("volume_set", value)


class ScrollAction(ContinuousAction):
    def __init__(self, platform: ContinuousPlatform, *, direction: str = "vertical", **kwargs: Any):
        super().__init__(platform, **kwargs)
        if direction not in {"vertical", "horizontal"}:
            raise ValueError("direction must be vertical or horizontal")
        self.direction = direction

    def _apply(self, value: float, old_value: float | None) -> None:
        if old_value is None:
            return
        delta = (value - old_value) * 80
        self.platform.mouse_scroll(
            delta if self.direction == "horizontal" else 0,
            delta if self.direction == "vertical" else 0,
        )


class ZoomAction(ContinuousAction):
    def _apply(self, value: float, old_value: float | None) -> None:
        if old_value is None:
            return
        self.platform.system_action("zoom_in" if value > old_value else "zoom_out")


def create_continuous_action(
    action_config: dict[str, Any], platform: ContinuousPlatform
) -> ContinuousAction:
    action_type = str(action_config.get("type", ""))
    kwargs = {
        key: action_config[key]
        for key in ("update_interval_ms", "invert", "minimum_delta")
        if key in action_config
    }
    if action_type == "volume":
        return VolumeAction(platform, **kwargs)
    if action_type == "scroll":
        return ScrollAction(
            platform, direction=action_config.get("direction", "vertical"), **kwargs
        )
    if action_type == "zoom":
        return ZoomAction(platform, **kwargs)
    raise ValueError(f"unsupported continuous action type: {action_type}")


__all__ = [
    "ContinuousAction",
    "ScrollAction",
    "VolumeAction",
    "ZoomAction",
    "create_continuous_action",
]
