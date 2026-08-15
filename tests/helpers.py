from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from gesture_command.domain import Handedness, HandObservation


def make_hand(
    extended: set[str] | None = None,
    *,
    handedness: Handedness = Handedness.RIGHT,
    timestamp: float = 1.0,
    track_id: str = "right-1",
    translate: tuple[float, float] = (0.0, 0.0),
    scale: float = 1.0,
) -> HandObservation:
    extended = extended or set()
    points: list[tuple[float, float, float]] = [(0.5, 0.82, 0.0)] * 21
    points[0] = (0.5, 0.88, 0.0)
    finger_data = {
        "index": (5, 0.38),
        "middle": (9, 0.47),
        "ring": (13, 0.56),
        "pinky": (17, 0.64),
    }
    for name, (mcp, x) in finger_data.items():
        if name in extended:
            points[mcp : mcp + 4] = [
                (x, 0.65, 0.0),
                (x, 0.50, -0.01),
                (x, 0.36, -0.02),
                (x, 0.20, -0.03),
            ]
        else:
            points[mcp : mcp + 4] = [
                (x, 0.65, 0.0),
                (x, 0.54, -0.01),
                (x + 0.05, 0.58, -0.02),
                (x + 0.02, 0.67, -0.01),
            ]
    if "thumb" in extended:
        points[1:5] = [
            (0.41, 0.70, 0.0),
            (0.32, 0.62, -0.01),
            (0.23, 0.55, -0.02),
            (0.14, 0.48, -0.03),
        ]
    else:
        points[1:5] = [
            (0.43, 0.73, 0.0),
            (0.38, 0.67, -0.01),
            (0.40, 0.62, -0.01),
            (0.46, 0.64, 0.0),
        ]
    transformed = []
    for x, y, z in points:
        transformed.append(
            (
                0.5 + (x - 0.5) * scale + translate[0],
                0.5 + (y - 0.5) * scale + translate[1],
                z * scale,
            )
        )
    return HandObservation(tuple(transformed), handedness, 0.99, timestamp, track_id)


def pinch(hand: HandObservation, *, middle: bool = False) -> HandObservation:
    landmarks = list(hand.landmarks)
    target = 12 if middle else 8
    thumb = landmarks[4]
    landmarks[target] = (thumb[0] + 0.001, thumb[1] + 0.001, thumb[2])
    return HandObservation(
        tuple(landmarks), hand.handedness, hand.confidence, hand.timestamp, hand.track_id
    )


@dataclass
class FakePlatform:
    topology: Any
    calls: list[tuple[Any, ...]] = field(default_factory=list)
    position: tuple[float, float] = (100, 100)
    trusted: bool = True

    def accessibility_trusted(self, prompt: bool = False) -> bool:
        return self.trusted

    def keypress(self, keys: str) -> None:
        self.calls.append(("keypress", keys))

    def type_text(self, value: str) -> None:
        self.calls.append(("text", value))

    def click(self, button: str = "left", count: int = 1) -> None:
        self.calls.append(("click", button, count))

    def mouse_down(self, button: str = "left") -> None:
        self.calls.append(("down", button))

    def mouse_up(self, button: str = "left") -> None:
        self.calls.append(("up", button))

    def mouse_position(self) -> tuple[float, float]:
        return self.position

    def move_pointer(self, x: float, y: float, *, dragging: bool = False) -> None:
        self.position = (x, y)
        self.calls.append(("move", x, y, dragging))

    def scroll(self, vertical: float = 0, horizontal: float = 0) -> None:
        self.calls.append(("scroll", vertical, horizontal))

    def run_applescript(self, script: str, timeout: float = 10) -> str:
        self.calls.append(("applescript", script, timeout))
        return "ok"

    def run_shortcut(self, name: str) -> None:
        self.calls.append(("shortcut", name))

    def open_application(self, application: str) -> None:
        self.calls.append(("open_app", application))

    def media(self, command: str, value: float | None = None) -> None:
        self.calls.append(("media", command, value))

    def window_action(self, name: str) -> None:
        self.calls.append(("window", name))

    def system_action(self, name: str) -> None:
        self.calls.append(("system", name))

    def frontmost_application(self) -> tuple[str, str]:
        return "Safari", "com.apple.Safari"

    def release_all(self) -> None:
        self.calls.append(("release_all",))
