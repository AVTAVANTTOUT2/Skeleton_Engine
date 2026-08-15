"""Quartz display topology in global logical-point coordinates."""

from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DisplayInfo:
    display_id: int
    name: str
    x: float
    y: float
    width: float
    height: float
    pixel_width: int
    pixel_height: int
    scale: float
    primary: bool

    def contains(self, x: float, y: float) -> bool:
        return self.x <= x < self.x + self.width and self.y <= y < self.y + self.height


class ScreenTopology:
    def __init__(self, refresh_seconds: float = 2.0, provider: object | None = None):
        self.refresh_seconds = refresh_seconds
        self._provider = provider
        self._last_refresh = 0.0
        self._displays: tuple[DisplayInfo, ...] = ()

    @property
    def displays(self) -> tuple[DisplayInfo, ...]:
        if time.monotonic() - self._last_refresh >= self.refresh_seconds or not self._displays:
            self.refresh()
        return self._displays

    def refresh(self) -> tuple[DisplayInfo, ...]:
        if self._provider is not None:
            result = tuple(self._provider.displays())  # type: ignore[attr-defined]
        else:
            result = self._quartz_displays()
        if not result:
            result = (DisplayInfo(0, "Fallback display", 0, 0, 1920, 1080, 1920, 1080, 1, True),)
        self._displays = tuple(
            sorted(result, key=lambda display: (not display.primary, display.x, display.y))
        )
        self._last_refresh = time.monotonic()
        return self._displays

    @property
    def primary(self) -> DisplayInfo:
        return next((display for display in self.displays if display.primary), self.displays[0])

    @property
    def virtual_bounds(self) -> tuple[float, float, float, float]:
        displays = self.displays
        min_x = min(display.x for display in displays)
        min_y = min(display.y for display in displays)
        max_x = max(display.x + display.width for display in displays)
        max_y = max(display.y + display.height for display in displays)
        return min_x, min_y, max_x - min_x, max_y - min_y

    def display_at(self, x: float, y: float) -> DisplayInfo:
        return next((display for display in self.displays if display.contains(x, y)), self.primary)

    def next_display(self, current_id: int) -> DisplayInfo:
        displays = self.displays
        index = next(
            (
                position
                for position, display in enumerate(displays)
                if display.display_id == current_id
            ),
            0,
        )
        return displays[(index + 1) % len(displays)]

    def _quartz_displays(self) -> tuple[DisplayInfo, ...]:
        try:
            import Quartz

            result = Quartz.CGGetActiveDisplayList(32, None, None)
            display_ids = result[1] if isinstance(result, tuple) and len(result) >= 2 else []
            main_id = int(Quartz.CGMainDisplayID())
            displays: list[DisplayInfo] = []
            for raw_id in display_ids:
                display_id = int(raw_id)
                bounds = Quartz.CGDisplayBounds(display_id)
                width = float(bounds.size.width)
                height = float(bounds.size.height)
                pixel_width = int(Quartz.CGDisplayPixelsWide(display_id))
                pixel_height = int(Quartz.CGDisplayPixelsHigh(display_id))
                scale = pixel_width / width if width else 1.0
                displays.append(
                    DisplayInfo(
                        display_id,
                        f"Display {display_id}",
                        float(bounds.origin.x),
                        float(bounds.origin.y),
                        width,
                        height,
                        pixel_width,
                        pixel_height,
                        scale,
                        display_id == main_id,
                    )
                )
            return tuple(displays)
        except Exception:
            return ()
